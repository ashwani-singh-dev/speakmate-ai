from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ReportStatus = Literal["pending", "generating", "ready", "failed", "insufficient_data"]
AiStatus = Literal["not_requested", "pending", "ready", "failed", "skipped", "insufficient_data"]


class EvidenceOut(BaseModel):
    turn_id: str
    sequence: int
    speaker: Literal["user", "assistant"]
    excerpt: str
    char_start: int
    char_end: int


class FeedbackItemOut(BaseModel):
    id: str
    kind: Literal["observed", "audio", "ai_suggestion"]
    category: str
    title: str
    observation: str
    suggestion: str | None = None
    alternative_wording: str | None = None
    evidence_strength: Literal["single", "multiple"] | None = None
    user_rating: Literal["useful", "not_useful"] | None = None
    evidence: list[EvidenceOut]


class MetricsOut(BaseModel):
    method_version: str
    user_turns: int
    assistant_turns: int
    user_words: int
    avg_words_per_turn: float | None
    longest_turn_words: int
    filler_count: int
    filler_per_100_words: float | None
    filler_by_term: dict[str, int]
    questions_asked: int
    long_answers: int
    short_answers: int
    user_speaking_ms: int | None
    words_per_minute: float | None
    filler_per_minute: float | None
    notes: list[str]


class NextExercise(BaseModel):
    title: str
    instructions: str


class FeedbackReportOut(BaseModel):
    session_id: str
    status: ReportStatus
    ai_status: AiStatus
    ai_model: str | None
    ai_error: str | None
    intensity: str
    summary: str | None
    next_exercise: NextExercise | None
    discarded_items: int
    metrics: MetricsOut | None
    items: list[FeedbackItemOut]
    created_at: datetime
    completed_at: datetime | None


class RateFeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal["useful", "not_useful"] | None = Field(description="null clears the rating")


class ProgressPoint(BaseModel):
    session_id: str
    title: str
    started_at: datetime
    active_seconds: float
    user_turns: int
    user_words: int
    avg_words_per_turn: float | None
    filler_per_100_words: float | None
    questions_asked: int
    words_per_minute: float | None


class ProgressSummary(BaseModel):
    sessions_completed: int
    total_practice_seconds: float
    practice_days_last_30: int
    current_streak_days: int
    sufficient_data: bool
    message: str | None
    points: list[ProgressPoint]
    by_category: dict[str, int]
    method_notes: dict[str, Any]
