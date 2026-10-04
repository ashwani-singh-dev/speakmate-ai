from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, new_id, utcnow

if TYPE_CHECKING:
    from app.models.session import ConversationSession


class FeedbackReport(Base):
    __tablename__ = "feedback_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"), unique=True
    )
    # pending | generating | ready | failed | insufficient_data
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    intensity: Mapped[str] = mapped_column(String(12), default="standard")
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_exercise: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ai_status: Mapped[str] = mapped_column(String(24), default="not_requested")
    discarded_items: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    session: Mapped[ConversationSession] = relationship(back_populates="feedback_report")
    items: Mapped[list[FeedbackItem]] = relationship(
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="FeedbackItem.position",
        passive_deletes=True,
    )


class FeedbackItem(Base):
    __tablename__ = "feedback_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    report_id: Mapped[str] = mapped_column(ForeignKey("feedback_reports.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    # observed (transcript fact) | audio (measured) | ai_suggestion (LLM coaching)
    kind: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    observation: Mapped[str] = mapped_column(Text)
    suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    alternative_wording: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Derived from validated evidence count; never the model's self-reported confidence.
    evidence_strength: Mapped[str | None] = mapped_column(String(12), nullable=True)
    user_rating: Mapped[str | None] = mapped_column(String(12), nullable=True)
    rated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    report: Mapped[FeedbackReport] = relationship(back_populates="items")
    evidence: Mapped[list[FeedbackEvidence]] = relationship(
        back_populates="item", cascade="all, delete-orphan", passive_deletes=True
    )


class FeedbackEvidence(Base):
    """A verbatim excerpt of a stored turn that supports a feedback item."""

    __tablename__ = "feedback_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    item_id: Mapped[str] = mapped_column(ForeignKey("feedback_items.id", ondelete="CASCADE"), index=True)
    turn_id: Mapped[str] = mapped_column(ForeignKey("conversation_turns.id", ondelete="CASCADE"), index=True)
    speaker: Mapped[str] = mapped_column(String(12))
    excerpt: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)

    item: Mapped[FeedbackItem] = relationship(back_populates="evidence")
