from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.sessions import Difficulty, FeedbackIntensity, Style


class Preferences(BaseModel):
    """User preferences. Stored per owner; unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=40, pattern=r"^[\w .'-]*$")
    default_style: Style = "friendly"
    default_difficulty: Difficulty = "standard"
    default_feedback_intensity: FeedbackIntensity = "standard"
    default_duration_minutes: int | None = Field(default=None, ge=1, le=60)
    voice_enabled: bool = True
    speech_speed: float = Field(default=1.0, ge=0.7, le=1.3)
    hints_enabled: bool = True
    # hands_free: speech is detected automatically (voice activity detection in the browser).
    talk_mode: Literal["toggle", "hold", "hands_free"] = "toggle"
    # Hands-free only: allow interrupting the partner by speaking (headphones recommended).
    voice_interrupts: bool = False
    show_live_transcript: bool = True
    transcript_text_size: Literal["standard", "large", "x-large"] = "standard"
    reduce_motion: Literal["system", "reduce", "allow"] = "system"
    # Sessions older than this are deleted automatically. None keeps history until you delete it.
    retention_days: Literal[7, 30, 90, 365] | None = None


class PreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=40, pattern=r"^[\w .'-]*$")
    default_style: Style | None = None
    default_difficulty: Difficulty | None = None
    default_feedback_intensity: FeedbackIntensity | None = None
    default_duration_minutes: int | None = Field(default=None, ge=0, le=60, description="0 = open-ended")
    voice_enabled: bool | None = None
    speech_speed: float | None = Field(default=None, ge=0.7, le=1.3)
    hints_enabled: bool | None = None
    talk_mode: Literal["toggle", "hold", "hands_free"] | None = None
    voice_interrupts: bool | None = None
    show_live_transcript: bool | None = None
    transcript_text_size: Literal["standard", "large", "x-large"] | None = None
    reduce_motion: Literal["system", "reduce", "allow"] | None = None
    retention_days: Literal[0, 7, 30, 90, 365] | None = Field(default=None, description="0 = keep forever")
