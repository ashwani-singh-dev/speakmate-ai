"""Session persistence service. Every query is scoped by owner_id."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.conversation.context import HistoryTurn
from app.conversation.text import count_words
from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.db.session import Database
from app.models import ConversationSession, ConversationTurn, FeedbackReport, Scenario, SessionMetrics
from app.schemas.sessions import (
    ScenarioBrief,
    SessionDetail,
    SessionListItem,
    SessionOut,
    SessionPage,
    SessionSettings,
    TurnOut,
)


def _brief(snapshot: dict[str, Any], scenario_id: str | None) -> ScenarioBrief:
    return ScenarioBrief(
        id=scenario_id,
        title=snapshot.get("title", "Practice"),
        category=snapshot.get("category", "everyday"),
        goal=snapshot.get("goal", ""),
        ai_role=snapshot.get("ai_role", ""),
        who_starts=snapshot.get("who_starts", "user"),
        learning_objectives=list(snapshot.get("learning_objectives") or []),
        hints=list(snapshot.get("hints") or []),
        success_criteria=list(snapshot.get("success_criteria") or []),
    )


def to_session_out(model: ConversationSession, *, with_turns: bool = False) -> SessionOut | SessionDetail:
    turns = list(model.turns) if with_turns else []
    user_turns = sum(1 for t in model.turns if t.role == "user") if with_turns else None
    base: dict[str, Any] = {
        "id": model.id,
        "title": model.title,
        "status": model.status,
        "scenario": _brief(model.scenario_snapshot, model.scenario_id),
        "settings": SessionSettings.model_validate(model.settings),
        "providers": model.providers,
        "privacy_level": model.privacy_level,
        "active_seconds": round(model.active_seconds, 1),
        "started_at": model.started_at,
        "ended_at": model.ended_at,
        "last_activity_at": model.last_activity_at,
        "end_reason": model.end_reason,
        "feedback_status": model.feedback_report.status if model.feedback_report else None,
    }
    if user_turns is not None:
        base["user_turns"] = user_turns
    if with_turns:
        return SessionDetail(**base, turns=[TurnOut.model_validate(t) for t in turns])
    return SessionOut(**base)


class SessionService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # --- queries ----------------------------------------------------------------------------

    @staticmethod
    def _load(session: Session, owner_id: str, session_id: str) -> ConversationSession:
        stmt = (
            select(ConversationSession)
            .where(ConversationSession.id == session_id, ConversationSession.owner_id == owner_id)
            .options(
                selectinload(ConversationSession.turns), selectinload(ConversationSession.feedback_report)
            )
        )
        found = session.scalars(stmt).first()
        if found is None:
            raise NotFoundError(
                "That practice session does not exist or was deleted.", code="session_not_found"
            )
        return found

    def get(self, owner_id: str, session_id: str) -> SessionDetail:
        with self.db.session() as s:
            detail = to_session_out(self._load(s, owner_id, session_id), with_turns=True)
            assert isinstance(detail, SessionDetail)
            return detail

    def exists(self, owner_id: str, session_id: str) -> bool:
        with self.db.session() as s:
            stmt = select(ConversationSession.id).where(
                ConversationSession.id == session_id, ConversationSession.owner_id == owner_id
            )
            return s.scalar(stmt) is not None

    def history(self, session_id: str) -> list[HistoryTurn]:
        with self.db.session() as s:
            rows = s.execute(
                select(ConversationTurn.role, ConversationTurn.text, ConversationTurn.status)
                .where(ConversationTurn.session_id == session_id)
                .order_by(ConversationTurn.sequence)
            ).all()
            return [HistoryTurn(role=r.role, text=r.text, status=r.status) for r in rows]

    def user_turn_count(self, session_id: str) -> int:
        with self.db.session() as s:
            return int(
                s.scalar(
                    select(func.count()).where(
                        ConversationTurn.session_id == session_id, ConversationTurn.role == "user"
                    )
                )
                or 0
            )

    def delete_unused(self, session_id: str) -> None:
        """Remove a session that never received a user turn (no data worth keeping)."""
        with self.db.session() as s:
            s.execute(delete(ConversationSession).where(ConversationSession.id == session_id))

    def turn_count(self, session_id: str) -> int:
        with self.db.session() as s:
            return int(s.scalar(select(func.count()).where(ConversationTurn.session_id == session_id)) or 0)

    def list_sessions(
        self,
        owner_id: str,
        *,
        query: str | None = None,
        category: str | None = None,
        scenario_id: str | None = None,
        status: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> SessionPage:
        with self.db.session() as s:
            stmt = select(ConversationSession).where(ConversationSession.owner_id == owner_id)
            if scenario_id:
                stmt = stmt.where(ConversationSession.scenario_id == scenario_id)
            if category:
                stmt = stmt.join(Scenario, Scenario.id == ConversationSession.scenario_id).where(
                    Scenario.category == category
                )
            if status:
                stmt = stmt.where(ConversationSession.status == status)
            if date_from:
                stmt = stmt.where(ConversationSession.started_at >= date_from)
            if date_to:
                stmt = stmt.where(ConversationSession.started_at <= date_to)
            if query:
                like = f"%{query.strip()[:100]}%"
                turn_match = (
                    select(ConversationTurn.session_id)
                    .where(ConversationTurn.text.ilike(like))
                    .scalar_subquery()
                )
                stmt = stmt.where(
                    or_(ConversationSession.title.ilike(like), ConversationSession.id.in_(turn_match))
                )
            total = int(s.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
            rows = s.scalars(
                stmt.options(
                    selectinload(ConversationSession.feedback_report),
                    selectinload(ConversationSession.metrics),
                )
                .order_by(ConversationSession.started_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
            ids = [r.id for r in rows]
            counts: dict[str, tuple[int, int]] = {}
            previews: dict[str, str] = {}
            if ids:
                for sid, n, words in s.execute(
                    select(
                        ConversationTurn.session_id,
                        func.count(),
                        func.coalesce(func.sum(ConversationTurn.word_count), 0),
                    )
                    .where(ConversationTurn.session_id.in_(ids), ConversationTurn.role == "user")
                    .group_by(ConversationTurn.session_id)
                ).all():
                    counts[sid] = (int(n), int(words))
                for sid, text in s.execute(
                    select(ConversationTurn.session_id, ConversationTurn.text)
                    .where(ConversationTurn.session_id.in_(ids), ConversationTurn.role == "user")
                    .order_by(ConversationTurn.session_id, ConversationTurn.sequence)
                ).all():
                    previews.setdefault(sid, text[:160])
            items = [
                SessionListItem(
                    id=r.id,
                    title=r.title,
                    status=r.status,
                    scenario_id=r.scenario_id,
                    category=r.scenario_snapshot.get("category", "everyday"),
                    started_at=r.started_at,
                    ended_at=r.ended_at,
                    active_seconds=round(r.active_seconds, 1),
                    user_turns=counts.get(r.id, (0, 0))[0],
                    user_words=counts.get(r.id, (0, 0))[1],
                    feedback_status=r.feedback_report.status if r.feedback_report else None,
                    preview=previews.get(r.id),
                )
                for r in rows
            ]
            return SessionPage(items=items, total=total, limit=limit, offset=offset)

    # --- commands ---------------------------------------------------------------------------

    def create(
        self,
        owner_id: str,
        *,
        scenario: Scenario,
        snapshot: dict[str, Any],
        settings: SessionSettings,
        providers: dict[str, Any],
        privacy_level: str,
    ) -> SessionDetail:
        with self.db.session() as s:
            model = ConversationSession(
                owner_id=owner_id,
                scenario_id=scenario.id,
                title=scenario.title,
                scenario_snapshot=snapshot,
                settings=settings.model_dump(),
                providers=providers,
                privacy_level=privacy_level,
                status="active",
            )
            s.add(model)
            s.flush()
            s.refresh(model, attribute_names=["turns", "feedback_report"])
            detail = to_session_out(model, with_turns=True)
            assert isinstance(detail, SessionDetail)
            return detail

    def add_turn(
        self,
        session_id: str,
        *,
        role: str,
        text: str,
        source: str,
        client_turn_id: str | None = None,
        status: str = "completed",
        audio_duration_ms: int | None = None,
        speech_duration_ms: int | None = None,
        stt_segments: list[dict[str, Any]] | None = None,
        latency: dict[str, Any] | None = None,
    ) -> TurnOut:
        """Append a turn. Idempotent per (session, client_turn_id)."""
        for _attempt in range(3):
            try:
                with self.db.session() as s:
                    if client_turn_id:
                        existing = s.scalars(
                            select(ConversationTurn).where(
                                ConversationTurn.session_id == session_id,
                                ConversationTurn.client_turn_id == client_turn_id,
                            )
                        ).first()
                        if existing is not None:
                            return TurnOut.model_validate(existing)
                    last_seq = s.scalar(
                        select(func.max(ConversationTurn.sequence)).where(
                            ConversationTurn.session_id == session_id
                        )
                    )
                    next_seq = 0 if last_seq is None else int(last_seq) + 1
                    turn = ConversationTurn(
                        session_id=session_id,
                        sequence=next_seq,
                        role=role,
                        text=text,
                        source=source,
                        status=status,
                        client_turn_id=client_turn_id,
                        word_count=count_words(text),
                        audio_duration_ms=audio_duration_ms,
                        speech_duration_ms=speech_duration_ms,
                        stt_segments=stt_segments,
                        latency=latency,
                    )
                    s.add(turn)
                    parent = s.get(ConversationSession, session_id)
                    if parent is None:
                        raise NotFoundError("Session not found.", code="session_not_found")
                    parent.last_activity_at = utcnow()
                    s.flush()
                    return TurnOut.model_validate(turn)
            except IntegrityError:
                continue  # concurrent insert raced us for the sequence number; retry
        raise RuntimeError("Could not persist the turn after retries.")

    def update_turn_latency(self, turn_id: str, latency: dict[str, Any]) -> None:
        with self.db.session() as s:
            turn = s.get(ConversationTurn, turn_id)
            if turn is not None:
                turn.latency = {**(turn.latency or {}), **latency}

    def add_active_time(self, session_id: str, seconds: float) -> None:
        if seconds <= 0:
            return
        with self.db.session() as s:
            model = s.get(ConversationSession, session_id)
            if model is not None:
                model.active_seconds = float(model.active_seconds or 0) + seconds
                model.last_activity_at = utcnow()

    def set_status(self, session_id: str, status: str, *, end_reason: str | None = None) -> None:
        with self.db.session() as s:
            model = s.get(ConversationSession, session_id)
            if model is None:
                raise NotFoundError("Session not found.", code="session_not_found")
            model.status = status
            if end_reason:
                model.end_reason = end_reason
            if status in ("completed", "failed"):
                model.ended_at = model.ended_at or utcnow()

    def delete(self, owner_id: str, session_id: str) -> int:
        with self.db.session() as s:
            result = s.execute(
                delete(ConversationSession).where(
                    ConversationSession.id == session_id, ConversationSession.owner_id == owner_id
                )
            )
            if not result.rowcount:  # type: ignore[attr-defined]
                raise NotFoundError(
                    "That practice session does not exist or was already deleted.", code="session_not_found"
                )
            return int(result.rowcount)  # type: ignore[attr-defined]

    def delete_all(self, owner_id: str) -> int:
        with self.db.session() as s:
            result = s.execute(delete(ConversationSession).where(ConversationSession.owner_id == owner_id))
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    def delete_older_than(self, owner_id: str, cutoff: datetime) -> int:
        with self.db.session() as s:
            result = s.execute(
                delete(ConversationSession).where(
                    ConversationSession.owner_id == owner_id, ConversationSession.started_at < cutoff
                )
            )
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    def mark_stale_active_as_interrupted(self, owner_id: str, before: datetime) -> int:
        """Sessions left 'active' by a crash or closed tab become 'interrupted' (resumable)."""
        with self.db.session() as s:
            rows = s.scalars(
                select(ConversationSession).where(
                    ConversationSession.owner_id == owner_id,
                    ConversationSession.status.in_(("active", "paused")),
                    ConversationSession.last_activity_at < before,
                )
            ).all()
            for row in rows:
                row.status = "interrupted"
            return len(rows)

    def export(self, owner_id: str, session_ids: list[str] | None = None) -> dict[str, Any]:
        with self.db.session() as s:
            stmt = (
                select(ConversationSession)
                .where(ConversationSession.owner_id == owner_id)
                .options(
                    selectinload(ConversationSession.turns),
                    selectinload(ConversationSession.metrics),
                    selectinload(ConversationSession.feedback_report).selectinload(FeedbackReport.items),
                )
                .order_by(ConversationSession.started_at)
            )
            if session_ids:
                stmt = stmt.where(ConversationSession.id.in_(session_ids))
            sessions = []
            for model in s.scalars(stmt).all():
                detail = to_session_out(model, with_turns=True)
                payload = detail.model_dump(mode="json")
                payload["metrics"] = _metrics_dict(model.metrics)
                report = model.feedback_report
                payload["feedback"] = (
                    {
                        "status": report.status,
                        "summary": report.summary,
                        "next_exercise": report.next_exercise,
                        "items": [
                            {
                                "kind": i.kind,
                                "category": i.category,
                                "title": i.title,
                                "observation": i.observation,
                                "suggestion": i.suggestion,
                                "alternative_wording": i.alternative_wording,
                                "user_rating": i.user_rating,
                            }
                            for i in report.items
                        ],
                    }
                    if report
                    else None
                )
                sessions.append(payload)
            return {
                "format": "speakmate-export",
                "version": 1,
                "exported_at": utcnow().isoformat(),
                "sessions": sessions,
            }


def _metrics_dict(metrics: SessionMetrics | None) -> dict[str, Any] | None:
    if metrics is None:
        return None
    return {
        "user_turns": metrics.user_turns,
        "user_words": metrics.user_words,
        "filler_count": metrics.filler_count,
        "questions_asked": metrics.questions_asked,
        "words_per_minute": metrics.words_per_minute,
    }
