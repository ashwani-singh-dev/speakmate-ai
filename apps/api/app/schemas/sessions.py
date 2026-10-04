from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Style = Literal[
    "friendly", "neutral_professional", "busy_client", "curious_interviewer", "skeptical_stakeholder"
]
Difficulty = Literal["gentle", "standard", "challenging"]
FeedbackIntensity = Literal["light", "standard", "detailed"]
SessionStatus = Literal["active", "paused", "completed", "interrupted", "failed"]


class SessionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style: Style = "friendly"
    difficulty: Difficulty = "standard"
    # None = open-ended session.
    duration_minutes: int | None = Field(default=None, ge=1, le=60)
    language: Literal["en"] = "en"
    voice_enabled: bool = True
    voice: str | None = Field(default=None, max_length=120, pattern=r"^[\w .()'-]+$")
    speech_speed: float = Field(default=1.0, ge=0.7, le=1.3)
    feedback_intensity: FeedbackIntensity = "standard"
    hints_enabled: bool = True
    focus_objectives: list[str] = Field(default_factory=list, max_length=8)


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9-]+$")
    settings: SessionSettings = Field(default_factory=SessionSettings)


class ProviderIdentity(BaseModel):
    provider: str
    display_name: str
    model: str | None = None
    voice: str | None = None
    locality: str


class TurnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence: int
    role: Literal["user", "assistant"]
    text: str
    status: Literal["completed", "interrupted"]
    source: Literal["voice", "text", "scripted"]
    word_count: int
    audio_duration_ms: int | None = None
    speech_duration_ms: int | None = None
    latency: dict[str, Any] | None = None
    created_at: datetime


class ScenarioBrief(BaseModel):
    id: str | None = None
    title: str
    category: str
    goal: str
    ai_role: str
    who_starts: Literal["user", "ai"]
    learning_objectives: list[str]
    hints: list[str]
    success_criteria: list[str] = []


class SessionOut(BaseModel):
    id: str
    title: str
    status: SessionStatus
    scenario: ScenarioBrief
    settings: SessionSettings
    providers: dict[str, ProviderIdentity]
    privacy_level: str
    active_seconds: float
    started_at: datetime
    ended_at: datetime | None = None
    last_activity_at: datetime
    end_reason: str | None = None
    user_turns: int = 0
    feedback_status: str | None = None


class SessionDetail(SessionOut):
    turns: list[TurnOut]


class SessionListItem(BaseModel):
    id: str
    title: str
    status: SessionStatus
    scenario_id: str | None
    category: str
    started_at: datetime
    ended_at: datetime | None
    active_seconds: float
    user_turns: int
    user_words: int
    feedback_status: str | None
    preview: str | None = Field(default=None, description="First user sentence, for search results.")


class SessionPage(BaseModel):
    items: list[SessionListItem]
    total: int
    limit: int
    offset: int


class EndSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["user_ended", "time_limit"] = "user_ended"


class DeleteResult(BaseModel):
    deleted: int
