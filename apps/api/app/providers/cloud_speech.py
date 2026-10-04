"""OpenAI speech adapters (optional cloud providers).

* Speech-to-text: POST /audio/transcriptions (multipart WAV upload).
* Text-to-speech: POST /audio/speech with `response_format="pcm"` (24 kHz, 16-bit mono).

Both send data to a third-party service and are only available with AI_MODE=hybrid,
OPENAI_API_KEY and explicit consent.
"""

from __future__ import annotations

import time

import httpx

from app.providers.audio.pcm import pcm_to_wav
from app.providers.base import (
    AudioInput,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    SpeechOptions,
    SynthesizedAudio,
    TranscriptionOptions,
    TranscriptionResult,
    VoiceInfo,
)
from app.providers.llm.openai_compatible import http_error

OPENAI_PCM_RATE = 24_000
OPENAI_VOICES = ("alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer")


def _client(base_url: str, api_key: str, transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(connect=5.0, read=60.0, write=30.0, pool=5.0),
        transport=transport,
    )


async def _health(client: httpx.AsyncClient, base_url: str, what: str) -> ProviderHealth:
    try:
        response = await client.get("/models", timeout=10.0)
    except httpx.HTTPError:
        return ProviderHealth(
            status="unavailable",
            message=f"Cannot reach {base_url}.",
            recovery="Check your internet connection.",
        )
    if response.status_code != 200:
        error = http_error("openai", response.status_code, response.text)
        return ProviderHealth(status="unavailable", message=error.message, recovery=error.recovery)
    return ProviderHealth(status="ready", message=f"OpenAI {what} reachable.")


class OpenAISpeechToText:
    name = "openai"

    def __init__(
        self, base_url: str, api_key: str, model: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.base_url = base_url
        self.model = model
        self._client = _client(base_url, api_key, transport)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="stt",
            provider="openai",
            display_name="OpenAI transcription",
            locality="cloud",
            model=self.model,
            languages=["multilingual"],
            input_formats=["wav"],
            sample_rate=16_000,
            data_sent=["your recorded audio for each turn"],
            limitations=[
                "Audio is uploaded to OpenAI for each turn. Usage may be billed.",
                "No word timings are returned, so speaking pace is not measured with this provider.",
            ],
        )

    async def health_check(self) -> ProviderHealth:
        return await _health(self._client, self.base_url, "transcription")

    async def transcribe(self, audio: AudioInput, options: TranscriptionOptions) -> TranscriptionResult:
        started = time.perf_counter()
        data = {"model": self.model, "response_format": "json"}
        if options.language and options.language != "auto":
            data["language"] = options.language
        try:
            response = await self._client.post(
                "/audio/transcriptions",
                data=data,
                files={"file": ("turn.wav", pcm_to_wav(audio.pcm, audio.sample_rate), "audio/wav")},
                timeout=options.timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "Transcription took too long.", code="timeout", provider="openai", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "Cannot reach OpenAI.", code="unreachable", provider="openai", retryable=True
            ) from exc
        if response.status_code != 200:
            raise http_error("openai", response.status_code, response.text)
        text = str(response.json().get("text", "")).strip()
        return TranscriptionResult(
            text=text,
            segments=[],
            language=options.language,
            audio_duration_ms=audio.duration_ms,
            processing_ms=(time.perf_counter() - started) * 1000,
        )

    async def aclose(self) -> None:
        await self._client.aclose()


class OpenAITextToSpeech:
    name = "openai"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        voice: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self.voice = voice if voice in OPENAI_VOICES else "alloy"
        self._client = _client(base_url, api_key, transport)

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="tts",
            provider="openai",
            display_name="OpenAI speech",
            locality="cloud",
            model=self.model,
            voice=self.voice,
            output_formats=["pcm_s16le"],
            sample_rate=OPENAI_PCM_RATE,
            languages=["multilingual"],
            data_sent=["your partner's reply text"],
            limitations=["Reply text is sent to OpenAI to be spoken. Usage may be billed."],
        )

    async def health_check(self) -> ProviderHealth:
        return await _health(self._client, self.base_url, "speech")

    async def list_voices(self) -> list[VoiceInfo]:
        return [VoiceInfo(id=v, display_name=v.title()) for v in OPENAI_VOICES]

    async def synthesize(self, text: str, voice: str | None, options: SpeechOptions) -> SynthesizedAudio:
        started = time.perf_counter()
        chosen = voice if voice in OPENAI_VOICES else self.voice
        try:
            response = await self._client.post(
                "/audio/speech",
                json={
                    "model": self.model,
                    "voice": chosen,
                    "input": text,
                    "response_format": "pcm",
                    "speed": options.speed,
                },
                timeout=options.timeout_s,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "Speech synthesis took too long.", code="timeout", provider="openai", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "Cannot reach OpenAI.", code="unreachable", provider="openai", retryable=True
            ) from exc
        if response.status_code != 200:
            raise http_error("openai", response.status_code, response.text)
        pcm = response.content
        if len(pcm) % 2:
            pcm = pcm[:-1]
        return SynthesizedAudio(
            pcm=pcm,
            sample_rate=OPENAI_PCM_RATE,
            processing_ms=(time.perf_counter() - started) * 1000,
            text=text,
        )

    async def aclose(self) -> None:
        await self._client.aclose()
