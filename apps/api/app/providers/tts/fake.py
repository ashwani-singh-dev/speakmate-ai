"""Deterministic fake TTS for automated tests: a quiet 220 Hz tone sized to the text."""

from __future__ import annotations

import asyncio
import math
import struct

from app.providers.base import (
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    SpeechOptions,
    SynthesizedAudio,
    VoiceInfo,
)

NAME = "fake"
SAMPLE_RATE = 16_000


class FakeTextToSpeech:
    name = NAME

    def __init__(
        self, ms_per_char: int = 4, delay_s: float = 0.0, fail_with: ProviderError | None = None
    ) -> None:
        self.ms_per_char = ms_per_char
        self.delay_s = delay_s
        self.fail_with = fail_with
        self.calls: list[str] = []

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="tts",
            provider=NAME,
            display_name="Test provider (fake TTS)",
            locality="test",
            model="tone",
            voice="tone",
            output_formats=["pcm_s16le"],
            sample_rate=SAMPLE_RATE,
            limitations=["Deterministic test double that produces a tone, not speech."],
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(status="ready", message="Fake TTS is ready (test mode).")

    async def list_voices(self) -> list[VoiceInfo]:
        return [VoiceInfo(id="tone", display_name="Tone (test)")]

    async def synthesize(self, text: str, voice: str | None, options: SpeechOptions) -> SynthesizedAudio:
        self.calls.append(text)
        if self.fail_with is not None:
            raise self.fail_with
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        samples = max(1, len(text) * self.ms_per_char * SAMPLE_RATE // 1000)
        pcm = b"".join(
            struct.pack("<h", int(800 * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE)))
            for i in range(samples)
        )
        return SynthesizedAudio(pcm=pcm, sample_rate=SAMPLE_RATE, processing_ms=1.0, text=text)

    async def aclose(self) -> None:
        return None
