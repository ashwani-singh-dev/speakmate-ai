"""Provider contracts.

Domain code (conversation engine, feedback engine, API) depends only on these
protocols and models. Concrete adapters live in `llm/`, `stt/` and `tts/` and keep
their request formats, authentication, retries and streaming details private.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.db.base import utcnow

ProviderKind = Literal["llm", "stt", "tts"]
# local: runs on this machine · network: another machine you control (e.g. remote Ollama)
# cloud: a third-party hosted service · test: deterministic fake for automated tests
Locality = Literal["local", "network", "cloud", "test"]
HealthStatus = Literal["ready", "degraded", "unavailable", "not_configured"]


class ProviderCapabilities(BaseModel):
    kind: ProviderKind
    provider: str
    display_name: str
    locality: Locality
    model: str | None = None
    voice: str | None = None
    streaming_input: bool = False
    streaming_output: bool = False
    languages: list[str] = Field(default_factory=list)
    input_formats: list[str] = Field(default_factory=list)
    output_formats: list[str] = Field(default_factory=list)
    sample_rate: int | None = None
    structured_output: bool = False
    # What leaves the machine when this provider is used (empty for local providers).
    data_sent: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ProviderHealth(BaseModel):
    status: HealthStatus
    message: str
    recovery: str | None = None
    latency_ms: float | None = None
    checked_at: datetime = Field(default_factory=utcnow)
    details: dict[str, Any] = Field(default_factory=dict)


class ProviderError(Exception):
    """A provider failure, normalised so the UI can explain and recover."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        provider: str,
        retryable: bool = False,
        recovery: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.provider = provider
        self.retryable = retryable
        self.recovery = recovery


# --- Language model -------------------------------------------------------------------


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class GenerationOptions(BaseModel):
    temperature: float = 0.7
    max_tokens: int = 220
    stop: list[str] | None = None
    # When set, the provider must constrain output to this JSON schema (if supported).
    json_schema: dict[str, Any] | None = None
    first_token_timeout_s: float = 30.0
    total_timeout_s: float = 90.0


class GenerationResult(BaseModel):
    text: str
    model: str
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    first_token_ms: float | None = None
    total_ms: float | None = None
    load_ms: float | None = None


@dataclass(slots=True)
class LlmDelta:
    text: str


@dataclass(slots=True)
class LlmDone:
    result: GenerationResult


LlmStreamEvent = LlmDelta | LlmDone


@runtime_checkable
class LanguageModelProvider(Protocol):
    name: str

    def capabilities(self) -> ProviderCapabilities: ...

    async def health_check(self) -> ProviderHealth: ...

    async def generate(self, messages: list[ChatMessage], options: GenerationOptions) -> GenerationResult: ...

    def stream(
        self, messages: list[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[LlmStreamEvent]:
        """Yield text deltas then a final LlmDone. Only if capabilities().streaming_output."""
        ...

    async def aclose(self) -> None: ...


# --- Speech-to-text ---------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class AudioInput:
    """Mono signed 16-bit little-endian PCM."""

    pcm: bytes
    sample_rate: int = 16_000

    @property
    def duration_ms(self) -> int:
        return int(len(self.pcm) / 2 / self.sample_rate * 1000)


class TranscriptionOptions(BaseModel):
    language: str = "en"
    prompt: str | None = None
    timeout_s: float = 30.0


class TranscriptSegment(BaseModel):
    start_ms: int
    end_ms: int
    text: str


class TranscriptionResult(BaseModel):
    text: str
    segments: list[TranscriptSegment] = Field(default_factory=list)
    language: str | None = None
    audio_duration_ms: int
    processing_ms: float

    @property
    def speech_span_ms(self) -> int | None:
        spoken = [s for s in self.segments if s.text.strip()]
        if not spoken:
            return None
        return max(0, spoken[-1].end_ms - spoken[0].start_ms)


@runtime_checkable
class SpeechToTextProvider(Protocol):
    name: str

    def capabilities(self) -> ProviderCapabilities: ...

    async def health_check(self) -> ProviderHealth: ...

    async def transcribe(self, audio: AudioInput, options: TranscriptionOptions) -> TranscriptionResult: ...

    async def aclose(self) -> None: ...


# --- Text-to-speech ----------------------------------------------------------------------


class VoiceInfo(BaseModel):
    id: str
    display_name: str
    language: str | None = None
    gender: str | None = None
    installed: bool = True
    license: str | None = None


class SpeechOptions(BaseModel):
    # 1.0 = natural pace; 0.85 slower, 1.15 faster.
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    timeout_s: float = 20.0


@dataclass(slots=True)
class SynthesizedAudio:
    """Mono signed 16-bit little-endian PCM."""

    pcm: bytes
    sample_rate: int
    processing_ms: float
    text: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> int:
        return int(len(self.pcm) / 2 / self.sample_rate * 1000)


@runtime_checkable
class TextToSpeechProvider(Protocol):
    name: str

    def capabilities(self) -> ProviderCapabilities: ...

    async def health_check(self) -> ProviderHealth: ...

    async def list_voices(self) -> list[VoiceInfo]: ...

    async def synthesize(self, text: str, voice: str | None, options: SpeechOptions) -> SynthesizedAudio: ...

    async def aclose(self) -> None: ...
