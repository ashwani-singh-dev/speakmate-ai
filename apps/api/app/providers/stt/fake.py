"""Deterministic fake STT for automated tests."""

from __future__ import annotations

import asyncio
from collections import deque

from app.providers.base import (
    AudioInput,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    TranscriptionOptions,
    TranscriptionResult,
    TranscriptSegment,
)

NAME = "fake"
DEFAULT_TRANSCRIPT = "Hi, I'm practising how to introduce myself and my recent project."


class FakeSpeechToText:
    name = NAME

    def __init__(
        self,
        transcripts: list[str] | None = None,
        delay_s: float = 0.0,
        fail_with: ProviderError | None = None,
    ) -> None:
        self.transcripts: deque[str] = deque(transcripts or [])
        self.delay_s = delay_s
        self.fail_with = fail_with
        self.calls = 0

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="stt",
            provider=NAME,
            display_name="Test provider (fake STT)",
            locality="test",
            model="fake-stt",
            languages=["en"],
            input_formats=["pcm_s16le_16khz_mono"],
            sample_rate=16_000,
            limitations=["Deterministic test double. It does not listen to the audio."],
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(status="ready", message="Fake STT is ready (test mode).")

    async def transcribe(self, audio: AudioInput, options: TranscriptionOptions) -> TranscriptionResult:
        self.calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        text = self.transcripts.popleft() if self.transcripts else DEFAULT_TRANSCRIPT
        duration = audio.duration_ms
        return TranscriptionResult(
            text=text,
            segments=[TranscriptSegment(start_ms=0, end_ms=duration, text=text)] if text else [],
            language="en",
            audio_duration_ms=duration,
            processing_ms=1.0,
        )

    async def aclose(self) -> None:
        return None
