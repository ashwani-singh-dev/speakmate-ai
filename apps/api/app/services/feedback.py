"""Feedback generation and persistence."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.db.session import Database
from app.feedback.evaluator import DraftItem, Evaluation, FeedbackEvaluator
from app.feedback.metrics import TranscriptMetrics, TurnView
from app.models import (
    ConversationSession,
    ConversationTurn,
    FeedbackEvidence,
    FeedbackItem,
    FeedbackReport,
    SessionMetrics,
)
from app.providers.registry import ProviderRegistry
from app.schemas.feedback import EvidenceOut, FeedbackItemOut, FeedbackReportOut, MetricsOut, NextExercise

logger = logging.getLogger(__name__)


def _metrics_out(m: SessionMetrics | None) -> MetricsOut | None:
    if m is None:
        return None
    details = m.details or {}
    return MetricsOut(
        method_version=m.method_version,
        user_turns=m.user_turns,
        assistant_turns=m.assistant_turns,
        user_words=m.user_words,
        avg_words_per_turn=m.avg_words_per_turn,
        longest_turn_words=m.longest_turn_words,
        filler_count=m.filler_count,
        filler_per_100_words=m.filler_per_100_words,
        filler_by_term=details.get("filler_by_term", {}),
        questions_asked=m.questions_asked,
        long_answers=m.long_answers,
        short_answers=details.get("short_answers", 0),
        user_speaking_ms=m.user_speaking_ms,
        words_per_minute=m.words_per_minute,
        filler_per_minute=m.filler_per_minute,
        notes=details.get("notes", []),
    )


class FeedbackService:
    def __init__(self, db: Database, registry: ProviderRegistry, *, max_tokens: int = 1400) -> None:
        self.db = db
        self.registry = registry
        self.max_tokens = max_tokens
        self._running: dict[str, asyncio.Task[None]] = {}

    # --- reads ------------------------------------------------------------------------------

    def get_report(self, owner_id: str, session_id: str) -> FeedbackReportOut:
        with self.db.session() as s:
            session = s.scalars(
                select(ConversationSession)
                .where(ConversationSession.id == session_id, ConversationSession.owner_id == owner_id)
                .options(
                    selectinload(ConversationSession.metrics),
                    selectinload(ConversationSession.feedback_report)
                    .selectinload(FeedbackReport.items)
                    .selectinload(FeedbackItem.evidence),
                    selectinload(ConversationSession.turns),
                )
            ).first()
            if session is None:
                raise NotFoundError("That practice session does not exist.", code="session_not_found")
            report = session.feedback_report
            if report is None:
                raise NotFoundError(
                    "Feedback is created when the session ends.",
                    code="feedback_not_found",
                    recovery="End the session to generate feedback.",
                )
            sequence = {t.id: t.sequence for t in session.turns}
            items = [
                FeedbackItemOut(
                    id=i.id,
                    kind=i.kind,
                    category=i.category,
                    title=i.title,
                    observation=i.observation,
                    suggestion=i.suggestion,
                    alternative_wording=i.alternative_wording,
                    evidence_strength=i.evidence_strength,
                    user_rating=i.user_rating,
                    evidence=[
                        EvidenceOut(
                            turn_id=e.turn_id,
                            sequence=sequence.get(e.turn_id, 0),
                            speaker=e.speaker,
                            excerpt=e.excerpt,
                            char_start=e.char_start,
                            char_end=e.char_end,
                        )
                        for e in i.evidence
                    ],
                )
                for i in report.items
            ]
            return FeedbackReportOut(
                session_id=session_id,
                status=report.status,
                ai_status=report.ai_status,
                ai_model=report.ai_model,
                ai_error=report.error_message,
                intensity=report.intensity,
                summary=report.summary,
                next_exercise=NextExercise(**report.next_exercise) if report.next_exercise else None,
                discarded_items=report.discarded_items,
                metrics=_metrics_out(session.metrics),
                items=items,
                created_at=report.created_at,
                completed_at=report.completed_at,
            )

    def rate_item(self, owner_id: str, session_id: str, item_id: str, rating: str | None) -> None:
        with self.db.session() as s:
            item = s.scalars(
                select(FeedbackItem)
                .join(FeedbackReport, FeedbackReport.id == FeedbackItem.report_id)
                .join(ConversationSession, ConversationSession.id == FeedbackReport.session_id)
                .where(
                    FeedbackItem.id == item_id,
                    FeedbackReport.session_id == session_id,
                    ConversationSession.owner_id == owner_id,
                )
            ).first()
            if item is None:
                raise NotFoundError("Feedback item not found.", code="feedback_item_not_found")
            item.user_rating = rating
            item.rated_at = utcnow() if rating else None

    # --- generation ---------------------------------------------------------------------------

    def _load_inputs(self, session_id: str) -> tuple[list[TurnView], dict[str, Any], dict[str, Any]]:
        with self.db.session() as s:
            session = s.get(ConversationSession, session_id)
            if session is None:
                raise NotFoundError("Session not found.", code="session_not_found")
            turns = s.scalars(
                select(ConversationTurn)
                .where(ConversationTurn.session_id == session_id)
                .order_by(ConversationTurn.sequence)
            ).all()
            views = [
                TurnView(
                    id=t.id,
                    sequence=t.sequence,
                    role=t.role,
                    text=t.text,
                    source=t.source,
                    speech_duration_ms=t.speech_duration_ms,
                    audio_duration_ms=t.audio_duration_ms,
                )
                for t in turns
            ]
            return views, dict(session.scenario_snapshot), dict(session.settings)

    def start(self, session_id: str) -> None:
        """Schedule generation in the background (no-op if already running)."""
        task = self._running.get(session_id)
        if task is not None and not task.done():
            return
        task = asyncio.get_running_loop().create_task(
            self.generate(session_id), name=f"feedback-{session_id}"
        )
        self._running[session_id] = task
        task.add_done_callback(lambda _t: self._running.pop(session_id, None))

    async def generate(self, session_id: str, *, ai_only: bool = False) -> None:
        try:
            turns, scenario, settings = await asyncio.to_thread(self._load_inputs, session_id)
            intensity = settings.get("feedback_intensity", "standard")
            objectives = list(settings.get("focus_objectives") or []) or list(
                scenario.get("learning_objectives") or []
            )
            llm = self.registry.llm()
            evaluator = FeedbackEvaluator(llm, max_tokens=self.max_tokens)

            if not ai_only:
                metrics = evaluator.calculate_transcript_metrics(turns)
                observed = evaluator.observed_items(metrics, turns)
                await asyncio.to_thread(self._save_observed, session_id, metrics, observed, intensity)
            await asyncio.to_thread(self._set_ai_status, session_id, "pending")

            evaluation = await evaluator.evaluate_transcript(
                turns, scenario=scenario, objectives=objectives[:8], intensity=intensity
            )
            await asyncio.to_thread(self._save_ai, session_id, evaluation)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("feedback_generation_failed", extra={"session_id": session_id})
            await asyncio.to_thread(self._mark_failed, session_id)

    async def regenerate_ai(self, owner_id: str, session_id: str) -> None:
        def _reset() -> None:
            with self.db.session() as s:
                session = s.get(ConversationSession, session_id)
                if session is None or session.owner_id != owner_id or session.feedback_report is None:
                    raise NotFoundError("Feedback not found.", code="feedback_not_found")
                report = session.feedback_report
                s.execute(
                    delete(FeedbackItem).where(
                        FeedbackItem.report_id == report.id, FeedbackItem.kind == "ai_suggestion"
                    )
                )
                report.summary = None
                report.next_exercise = None
                report.discarded_items = 0
                report.error_message = None
                report.ai_status = "pending"
                report.status = "generating"
                report.completed_at = None

        await asyncio.to_thread(_reset)
        task = asyncio.get_running_loop().create_task(self.generate(session_id, ai_only=True))
        self._running[session_id] = task

    # --- persistence helpers ---------------------------------------------------------------------

    @staticmethod
    def _add_items(s: Any, report: FeedbackReport, items: list[DraftItem], start_position: int) -> None:
        for offset, item in enumerate(items):
            row = FeedbackItem(
                report_id=report.id,
                position=start_position + offset,
                kind=item.kind,
                category=item.category,
                title=item.title[:200],
                observation=item.observation,
                suggestion=item.suggestion,
                alternative_wording=item.alternative_wording,
                evidence_strength=item.evidence_strength,
            )
            s.add(row)
            s.flush()
            for ev in item.evidence:
                s.add(
                    FeedbackEvidence(
                        item_id=row.id,
                        turn_id=ev.turn_id,
                        speaker=ev.speaker,
                        excerpt=ev.excerpt,
                        char_start=ev.start,
                        char_end=ev.end,
                    )
                )

    def _save_observed(
        self, session_id: str, metrics: TranscriptMetrics, observed: list[DraftItem], intensity: str
    ) -> None:
        with self.db.session() as s:
            session = s.get(ConversationSession, session_id)
            if session is None:
                return
            existing_metrics = s.get(SessionMetrics, session_id)
            if existing_metrics is not None:
                s.delete(existing_metrics)
                s.flush()
            s.add(
                SessionMetrics(
                    session_id=session_id,
                    method_version=metrics.method_version,
                    user_turns=metrics.user_turns,
                    assistant_turns=metrics.assistant_turns,
                    user_words=metrics.user_words,
                    avg_words_per_turn=metrics.avg_words_per_turn,
                    longest_turn_words=metrics.longest_turn_words,
                    filler_count=metrics.filler_count,
                    filler_per_100_words=metrics.filler_per_100_words,
                    questions_asked=metrics.questions_asked,
                    long_answers=len(metrics.long_answers),
                    user_speaking_ms=metrics.timed_speech_ms,
                    words_per_minute=metrics.words_per_minute,
                    filler_per_minute=metrics.filler_per_minute,
                    details={
                        "filler_by_term": metrics.filler_by_term,
                        "short_answers": len(metrics.short_answers),
                        "notes": metrics.notes,
                    },
                )
            )
            report = session.feedback_report
            if report is not None:
                s.delete(report)
                s.flush()
            report = FeedbackReport(
                session_id=session_id, status="generating", intensity=intensity, ai_status="pending"
            )
            s.add(report)
            s.flush()
            self._add_items(s, report, observed, 0)

    def _set_ai_status(self, session_id: str, status: str) -> None:
        with self.db.session() as s:
            report = s.scalars(select(FeedbackReport).where(FeedbackReport.session_id == session_id)).first()
            if report is not None:
                report.ai_status = status

    def _save_ai(self, session_id: str, evaluation: Evaluation) -> None:
        with self.db.session() as s:
            report = s.scalars(
                select(FeedbackReport)
                .where(FeedbackReport.session_id == session_id)
                .options(selectinload(FeedbackReport.items))
            ).first()
            if report is None:
                return
            ai_items = [i for i in evaluation.items if i.kind == "ai_suggestion"]
            self._add_items(s, report, ai_items, len(report.items))
            report.summary = evaluation.summary
            report.next_exercise = evaluation.next_exercise
            report.ai_model = evaluation.ai_model
            report.ai_status = evaluation.ai_status
            report.discarded_items = evaluation.discarded_items
            report.error_message = evaluation.ai_error
            report.status = "ready" if evaluation.sufficient else "insufficient_data"
            report.completed_at = utcnow()

    def _mark_failed(self, session_id: str) -> None:
        with self.db.session() as s:
            report = s.scalars(select(FeedbackReport).where(FeedbackReport.session_id == session_id)).first()
            if report is None:
                session = s.get(ConversationSession, session_id)
                if session is None:
                    return
                report = FeedbackReport(session_id=session_id, intensity="standard")
                s.add(report)
            report.status = "failed"
            report.ai_status = "failed"
            report.error_code = "internal_error"
            report.error_message = "Feedback could not be generated."
            report.completed_at = utcnow()

    async def aclose(self) -> None:
        for task in list(self._running.values()):
            task.cancel()
        for task in list(self._running.values()):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
