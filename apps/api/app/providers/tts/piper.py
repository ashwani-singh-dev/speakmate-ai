"""Piper adapter (local neural text-to-speech).

Piper (`piper-tts`, maintained at OHF-Voice/piper1-gpl) is GPL-3.0 and is an
optional dependency: install with `uv sync --extra piper`. It is imported lazily
so the rest of the application never depends on it.

Measured on an M4 with en_US-ljspeech-medium: ~0.5 s one-time voice load, then
~0.17 s to synthesise six seconds of speech.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from app.providers.base import (
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    SpeechOptions,
    SynthesizedAudio,
    VoiceInfo,
)

NAME = "piper"
VOICE_ID = re.compile(r"^[A-Za-z]{2,3}_[A-Za-z]{2}-[A-Za-z0-9_]+-(x_low|low|medium|high)$")
INSTALL_HINT = "Install Piper with `cd apps/api && uv sync --extra piper`."
VOICE_HINT = "Download a voice with `python3 scripts/models.py download piper-en_US-ljspeech-medium`."
_MAX_LOADED_VOICES = 2


def piper_installed() -> bool:
    return importlib.util.find_spec("piper") is not None


class PiperProvider:
    name = NAME

    def __init__(self, model_path: Path, voices_dir: Path) -> None:
        self.default_voice = model_path.name.removesuffix(".onnx")
        self.default_model_path = model_path
        self.voices_dir = voices_dir
        self._voices: OrderedDict[str, Any] = OrderedDict()
        self._lock = asyncio.Lock()

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="tts",
            provider=NAME,
            display_name="Piper",
            locality="local",
            model=self.default_voice,
            voice=self.default_voice,
            streaming_output=False,
            languages=[self.default_voice.split("-")[0].replace("_", "-")],
            output_formats=["pcm_s16le"],
            sample_rate=self._sample_rate(self.default_model_path),
            limitations=[
                "Synthesised sentence by sentence; long replies start playing after the first sentence is ready.",
                "Voice quality is natural but not human; expression and emotion are limited.",
            ],
        )

    @staticmethod
    def _sample_rate(model_path: Path) -> int | None:
        config = model_path.with_name(model_path.name + ".json")
        try:
            return int(json.loads(config.read_text(encoding="utf-8"))["audio"]["sample_rate"])
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            return None

    def _voice_path(self, voice: str | None) -> Path:
        voice_id = voice or self.default_voice
        if voice_id == self.default_voice:
            return self.default_model_path
        if not VOICE_ID.match(voice_id):
            raise ProviderError(f"Unknown voice '{voice_id}'.", code="voice_not_found", provider=NAME)
        path = (self.voices_dir / f"{voice_id}.onnx").resolve()
        if self.voices_dir.resolve() not in path.parents:
            raise ProviderError("Invalid voice path.", code="voice_not_found", provider=NAME)
        return path

    async def health_check(self) -> ProviderHealth:
        if not piper_installed():
            return ProviderHealth(
                status="unavailable", message="Piper is not installed.", recovery=INSTALL_HINT
            )
        path = self.default_model_path
        if not path.is_file() or not path.with_name(path.name + ".json").is_file():
            return ProviderHealth(
                status="not_configured",
                message=f"The Piper voice '{self.default_voice}' is not downloaded.",
                recovery=VOICE_HINT,
            )
        return ProviderHealth(
            status="ready",
            message=f"Piper is installed with the {self.default_voice} voice.",
            details={"voice": self.default_voice, "loaded": self.default_voice in self._voices},
        )

    async def list_voices(self) -> list[VoiceInfo]:
        voices: list[VoiceInfo] = []
        if self.voices_dir.is_dir():
            for onnx in sorted(self.voices_dir.glob("*.onnx")):
                voice_id = onnx.name.removesuffix(".onnx")
                if not onnx.with_name(onnx.name + ".json").is_file():
                    continue
                parts = voice_id.split("-")
                voices.append(
                    VoiceInfo(
                        id=voice_id,
                        display_name=parts[1].replace("_", " ").title() if len(parts) > 1 else voice_id,
                        language=parts[0].replace("_", "-"),
                    )
                )
        return voices

    def _load(self, voice_id: str, path: Path) -> Any:
        from piper import PiperVoice  # optional, GPL-3.0 dependency

        if voice_id in self._voices:
            self._voices.move_to_end(voice_id)
            return self._voices[voice_id]
        loaded = PiperVoice.load(str(path))
        self._voices[voice_id] = loaded
        while len(self._voices) > _MAX_LOADED_VOICES:
            self._voices.popitem(last=False)
        return loaded

    async def warm_up(self) -> None:
        if piper_installed() and self.default_model_path.is_file():
            async with self._lock:
                await asyncio.to_thread(self._load, self.default_voice, self.default_model_path)

    async def synthesize(self, text: str, voice: str | None, options: SpeechOptions) -> SynthesizedAudio:
        if not piper_installed():
            raise ProviderError(
                "Piper is not installed.", code="not_installed", provider=NAME, recovery=INSTALL_HINT
            )
        voice_id = voice or self.default_voice
        path = self._voice_path(voice_id)
        if not path.is_file():
            raise ProviderError(
                f"The voice '{voice_id}' is not downloaded.",
                code="voice_not_found",
                provider=NAME,
                recovery=VOICE_HINT,
            )
        started = time.perf_counter()
        async with self._lock:
            try:
                pcm, rate = await asyncio.wait_for(
                    asyncio.to_thread(self._synthesize_blocking, voice_id, path, text, options.speed),
                    timeout=options.timeout_s,
                )
            except TimeoutError as exc:
                raise ProviderError(
                    "Speech synthesis took too long.", code="timeout", provider=NAME, retryable=True
                ) from exc
            except ProviderError:
                raise
            except Exception as exc:
                raise ProviderError(
                    f"Piper failed: {type(exc).__name__}", code="engine_failed", provider=NAME, retryable=True
                ) from exc
        return SynthesizedAudio(
            pcm=pcm, sample_rate=rate, processing_ms=(time.perf_counter() - started) * 1000, text=text
        )

    def _synthesize_blocking(self, voice_id: str, path: Path, text: str, speed: float) -> tuple[bytes, int]:
        from piper import SynthesisConfig

        piper_voice = self._load(voice_id, path)
        config = SynthesisConfig(length_scale=1.0 / max(speed, 0.1))
        chunks = list(piper_voice.synthesize(text, syn_config=config))
        if not chunks:
            return b"", int(piper_voice.config.sample_rate)
        rate = int(chunks[0].sample_rate)
        return b"".join(chunk.audio_int16_bytes for chunk in chunks), rate

    async def aclose(self) -> None:
        self._voices.clear()
