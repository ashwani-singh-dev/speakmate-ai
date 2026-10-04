"""Live conversation WebSocket protocol (v1).

Transport: `WS /api/v1/sessions/{session_id}/live`.
* Client → server: JSON text frames (`ClientEvent`) and binary frames containing
  mono 16 kHz signed 16-bit little-endian PCM while a capture is open.
* Server → client: JSON text frames (`ServerEvent`).

Every response-related event carries `response_id`; clients must discard events
whose id is not the active response (this is how stale audio is never played).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.sessions import SessionDetail, TurnOut

PROTOCOL_VERSION = 1
_ID = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

ConversationStateName = Literal[
    "IDLE",
    "READY",
    "LISTENING",
    "TRANSCRIBING",
    "THINKING",
    "SPEAKING",
    "INTERRUPTED",
    "PAUSED",
    "COMPLETED",
    "ERROR",
]
ErrorStage = Literal["capture", "stt", "llm", "tts", "session", "protocol"]


class _Client(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Client → server --------------------------------------------------------------------


class SessionBegin(_Client):
    """Sent after a user gesture unlocks audio; plays the opening line if the AI starts."""

    type: Literal["session.begin"]


class InputAudioStart(_Client):
    type: Literal["input_audio.start"]
    turn_id: str = _ID
    sample_rate: Literal[16000] = 16000
    # True when the user starts speaking while the AI is thinking or speaking (barge-in).
    interrupt: bool = False


class InputAudioCommit(_Client):
    type: Literal["input_audio.commit"]
    turn_id: str = _ID


class InputAudioCancel(_Client):
    type: Literal["input_audio.cancel"]
    turn_id: str = _ID


class TextInput(_Client):
    """Typed reply — an accessible alternative to speaking."""

    type: Literal["text_input"]
    turn_id: str = _ID
    text: str = Field(min_length=1, max_length=20_000)


class ResponseCancel(_Client):
    type: Literal["response.cancel"]
    response_id: str | None = None


class PlaybackStarted(_Client):
    type: Literal["playback.started"]
    response_id: str = _ID


class PlaybackFinished(_Client):
    type: Literal["playback.finished"]
    response_id: str = _ID


class TurnRetry(_Client):
    """Retry the stage that failed (transcription, or the reply)."""

    type: Literal["turn.retry"]


class ErrorDismiss(_Client):
    type: Literal["error.dismiss"]


class SessionPause(_Client):
    type: Literal["session.pause"]


class SessionResume(_Client):
    type: Literal["session.resume"]


class SessionEnd(_Client):
    type: Literal["session.end"]
    reason: Literal["user_ended", "time_limit"] = "user_ended"


class SessionUpdate(_Client):
    type: Literal["session.update"]
    voice_enabled: bool | None = None


class Ping(_Client):
    type: Literal["ping"]


ClientEvent = Annotated[
    SessionBegin
    | InputAudioStart
    | InputAudioCommit
    | InputAudioCancel
    | TextInput
    | ResponseCancel
    | PlaybackStarted
    | PlaybackFinished
    | TurnRetry
    | ErrorDismiss
    | SessionPause
    | SessionResume
    | SessionEnd
    | SessionUpdate
    | Ping,
    Field(discriminator="type"),
]


# --- Server → client --------------------------------------------------------------------


class LiveLimits(BaseModel):
    sample_rate: int = 16000
    max_turn_seconds: int
    min_turn_ms: int
    max_text_chars: int


class LiveCapabilities(BaseModel):
    voice_output: bool
    streaming_text: bool
    partial_transcripts: bool
    stt_languages: list[str]


class SessionSnapshot(BaseModel):
    type: Literal["session.snapshot"] = "session.snapshot"
    protocol_version: int = PROTOCOL_VERSION
    session: SessionDetail
    state: ConversationStateName
    awaiting_begin: bool
    voice_enabled: bool
    capabilities: LiveCapabilities
    limits: LiveLimits


class StateChanged(BaseModel):
    type: Literal["session.state"] = "session.state"
    state: ConversationStateName
    previous: ConversationStateName
    reason: str | None = None
    turn_id: str | None = None
    response_id: str | None = None


class TranscriptFinal(BaseModel):
    type: Literal["transcript.final"] = "transcript.final"
    client_turn_id: str
    turn: TurnOut


class TranscriptEmpty(BaseModel):
    type: Literal["transcript.empty"] = "transcript.empty"
    client_turn_id: str
    reason: Literal["no_speech", "too_short", "unclear"]
    message: str


class ResponseStarted(BaseModel):
    type: Literal["response.started"] = "response.started"
    response_id: str
    in_reply_to: str | None = None


class ResponseTextDelta(BaseModel):
    type: Literal["response.text.delta"] = "response.text.delta"
    response_id: str
    index: int
    text: str


class ResponseAudioChunk(BaseModel):
    type: Literal["response.audio.chunk"] = "response.audio.chunk"
    response_id: str
    seq: int
    sample_rate: int
    duration_ms: int
    pcm_base64: str
    text: str


class ResponseAudioDone(BaseModel):
    type: Literal["response.audio.done"] = "response.audio.done"
    response_id: str
    chunks: int


class ResponseDone(BaseModel):
    type: Literal["response.done"] = "response.done"
    response_id: str
    status: Literal["completed", "interrupted", "failed"]
    turn: TurnOut | None = None


class TurnMetrics(BaseModel):
    """Measured latencies for one exchange, in milliseconds."""

    type: Literal["metrics.turn"] = "metrics.turn"
    response_id: str
    capture_ms: int | None = None
    stt_ms: float | None = None
    llm_first_token_ms: float | None = None
    llm_total_ms: float | None = None
    tts_first_chunk_ms: float | None = None
    first_audio_ms: float | None = Field(
        default=None, description="End of user speech → first audio chunk sent."
    )
    llm_cold_start: bool | None = None


class SessionNotice(BaseModel):
    type: Literal["session.notice"] = "session.notice"
    kind: Literal["time_limit_reached", "voice_degraded", "replaced_connection"]
    message: str


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: str
    message: str
    stage: ErrorStage
    recovery: str | None = None
    retryable: bool = False
    # Fatal errors put the session in ERROR; non-fatal ones are notices (e.g. voice failed, text shown).
    fatal: bool = True


class SessionEnded(BaseModel):
    type: Literal["session.ended"] = "session.ended"
    session_id: str
    status: str


class Pong(BaseModel):
    type: Literal["pong"] = "pong"


ServerEvent = Annotated[
    SessionSnapshot
    | StateChanged
    | TranscriptFinal
    | TranscriptEmpty
    | ResponseStarted
    | ResponseTextDelta
    | ResponseAudioChunk
    | ResponseAudioDone
    | ResponseDone
    | TurnMetrics
    | SessionNotice
    | ErrorEvent
    | SessionEnded
    | Pong,
    Field(discriminator="type"),
]
