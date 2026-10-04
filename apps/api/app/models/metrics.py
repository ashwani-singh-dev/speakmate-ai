from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow

if TYPE_CHECKING:
    from app.models.session import ConversationSession


class SessionMetrics(Base):
    """Deterministic metrics computed from the stored transcript and audio timings."""

    __tablename__ = "session_metrics"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    method_version: Mapped[str] = mapped_column(String(20))
    user_turns: Mapped[int] = mapped_column(Integer)
    assistant_turns: Mapped[int] = mapped_column(Integer)
    user_words: Mapped[int] = mapped_column(Integer)
    avg_words_per_turn: Mapped[float | None] = mapped_column(Float, nullable=True)
    longest_turn_words: Mapped[int] = mapped_column(Integer, default=0)
    filler_count: Mapped[int] = mapped_column(Integer, default=0)
    filler_per_100_words: Mapped[float | None] = mapped_column(Float, nullable=True)
    questions_asked: Mapped[int] = mapped_column(Integer, default=0)
    long_answers: Mapped[int] = mapped_column(Integer, default=0)
    # Audio-derived; null when there is not enough recorded speech.
    user_speaking_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    words_per_minute: Mapped[float | None] = mapped_column(Float, nullable=True)
    filler_per_minute: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    session: Mapped[ConversationSession] = relationship(back_populates="metrics")
