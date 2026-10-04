from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, new_id, utcnow

if TYPE_CHECKING:
    from app.models.feedback import FeedbackReport
    from app.models.metrics import SessionMetrics


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    scenario_id: Mapped[str | None] = mapped_column(
        ForeignKey("scenarios.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(160))
    # Frozen copy of the scenario at session start, so history stays accurate
    # even if the scenario definition changes later.
    scenario_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON)
    providers: Mapped[dict[str, Any]] = mapped_column(JSON)
    privacy_level: Mapped[str] = mapped_column(String(10), default="local")
    # active | paused | completed | interrupted | failed
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    end_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    active_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    context_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    turns: Mapped[list[ConversationTurn]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ConversationTurn.sequence",
        passive_deletes=True,
    )
    metrics: Mapped[SessionMetrics | None] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )
    feedback_report: Mapped[FeedbackReport | None] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True, uselist=False
    )

    __table_args__ = (Index("ix_sessions_owner_created", "owner_id", "created_at"),)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    text: Mapped[str] = mapped_column(Text)
    # completed | interrupted
    status: Mapped[str] = mapped_column(String(20), default="completed")
    # voice | text | scripted (scenario opening line)
    source: Mapped[str] = mapped_column(String(12))
    client_turn_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    # Measured length of the captured audio for voice turns.
    audio_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Span between first and last recognised speech segment (whisper timestamps).
    speech_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stt_segments: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    latency: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    session: Mapped[ConversationSession] = relationship(back_populates="turns")

    __table_args__ = (
        UniqueConstraint("session_id", "sequence"),
        UniqueConstraint("session_id", "client_turn_id"),
    )
