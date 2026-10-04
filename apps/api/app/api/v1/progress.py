from __future__ import annotations

import asyncio
from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import ContainerDep, OwnerDep
from app.db.base import utcnow
from app.models import ConversationSession
from app.schemas.feedback import ProgressPoint, ProgressSummary

router = APIRouter(tags=["progress"])
MIN_SESSIONS_FOR_TRENDS = 3


@router.get("/progress", response_model=ProgressSummary, summary="Practice history and evidence-based trends")
async def progress(container: ContainerDep, owner: OwnerDep) -> ProgressSummary:
    def _compute() -> ProgressSummary:
        with container.db.session() as s:
            rows = s.scalars(
                select(ConversationSession)
                .where(ConversationSession.owner_id == owner, ConversationSession.status == "completed")
                .options(selectinload(ConversationSession.metrics))
                .order_by(ConversationSession.started_at)
            ).all()
            points = []
            by_category: dict[str, int] = {}
            days: set[date] = set()
            total_seconds = 0.0
            for row in rows:
                total_seconds += row.active_seconds or 0
                days.add(row.started_at.date())
                category = row.scenario_snapshot.get("category", "everyday")
                by_category[category] = by_category.get(category, 0) + 1
                m = row.metrics
                if m is None or m.user_turns == 0:
                    continue
                points.append(
                    ProgressPoint(
                        session_id=row.id,
                        title=row.title,
                        started_at=row.started_at,
                        active_seconds=round(row.active_seconds or 0, 1),
                        user_turns=m.user_turns,
                        user_words=m.user_words,
                        avg_words_per_turn=m.avg_words_per_turn,
                        filler_per_100_words=m.filler_per_100_words,
                        questions_asked=m.questions_asked,
                        words_per_minute=m.words_per_minute,
                    )
                )
            today = utcnow().date()
            recent_days = {d for d in days if d >= today - timedelta(days=29)}
            streak = 0
            cursor = today if today in days else today - timedelta(days=1)
            while cursor in days:
                streak += 1
                cursor -= timedelta(days=1)
            sufficient = len(points) >= MIN_SESSIONS_FOR_TRENDS
            return ProgressSummary(
                sessions_completed=len(rows),
                total_practice_seconds=round(total_seconds, 1),
                practice_days_last_30=len(recent_days),
                current_streak_days=streak,
                sufficient_data=sufficient,
                message=None
                if sufficient
                else f"Trends appear after {MIN_SESSIONS_FOR_TRENDS} completed sessions with spoken or typed turns.",
                points=points,
                by_category=by_category,
                method_notes={
                    "practice_time": "Active time in the practice studio, excluding pauses.",
                    "avg_words_per_turn": "Total words you said divided by your number of turns.",
                    "filler_per_100_words": "Likely filler words (rule-based, see Settings) per 100 words you said. "
                    "Speech recognition often omits “um”/“uh”, so this undercounts.",
                    "questions_asked": "Sentences ending in a question mark, or starting with a question word.",
                    "words_per_minute": "Words in spoken answers divided by recognised speech time; approximate and "
                    "only shown with at least 30 seconds of timed speech.",
                    "streak": "Consecutive days (UTC) with at least one completed session, ending today or "
                    "yesterday.",
                },
            )

    return await asyncio.to_thread(_compute)
