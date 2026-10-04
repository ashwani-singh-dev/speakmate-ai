"""macOS `say` adapter (local, built into macOS, no download).

Text is passed through a temporary file (`-f`) rather than argv, so replies that
begin with "-" can never be interpreted as options. Higher-quality "Enhanced" and
"Premium" voices can be added in System Settings → Accessibility → Spoken Content.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

from app.providers.base import (
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    SpeechOptions,
    SynthesizedAudio,
    VoiceInfo,
)

NAME = "macos_say"
SAMPLE_RATE = 22_050
_BASE_WORDS_PER_MINUTE = 185
_VOICE_LINE = re.compile(r"^(?P<name>.+?)\s{2,}(?P<locale>[a-z]{2}_[A-Z]{2})\s+#")
_VOICE_NAME = re.compile(r"^[\w .()'-]{1,64}$")
_NOVELTY = {
    "Albert",
    "Bad News",
    "Bahh",
    "Bells",
    "Boing",
    "Bubbles",
    "Cellos",
    "Good News",
    "Jester",
    "Organ",
    "Superstar",
    "Trinoids",
    "Whisper",
    "Wobble",
    "Zarvox",
    "Deranged",
    "Hysterical",
    "Pipe Organ",
    "Junior",
    "Ralph",
    "Fred",
    "Kathy",
}


class MacOsSayProvider:
    name = NAME

    def __init__(self, voice: str = "Samantha") -> None:
        self.voice = voice
        self._tmp_root = Path(tempfile.mkdtemp(prefix="speakmate-tts-"))
        os.chmod(self._tmp_root, 0o700)

    @staticmethod
    def available() -> bool:
        return sys.platform == "darwin" and shutil.which("say") is not None

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            kind="tts",
            provider=NAME,
            display_name="macOS speech",
            locality="local",
            model="System voices",
            voice=self.voice,
            output_formats=["pcm_s16le"],
            sample_rate=SAMPLE_RATE,
            languages=["en-US", "en-GB", "many (system voices)"],
            limitations=[
                "Slower than Piper (about 0.7 s per sentence).",
                "Voice quality depends on which system voices are installed.",
            ],
        )

    async def health_check(self) -> ProviderHealth:
        if not self.available():
            return ProviderHealth(
                status="unavailable",
                message="The macOS `say` command is not available.",
                recovery="This provider only works on macOS.",
            )
        voices = await self.list_voices()
        if not any(v.id == self.voice for v in voices):
            return ProviderHealth(
                status="degraded",
                message=f"The voice '{self.voice}' was not found; macOS will use its default voice.",
                recovery="Pick an installed voice in Settings, or set MACOS_SAY_VOICE.",
            )
        return ProviderHealth(status="ready", message=f"macOS speech is ready with the {self.voice} voice.")

    async def list_voices(self) -> list[VoiceInfo]:
        if not self.available():
            return []
        process = await asyncio.create_subprocess_exec(
            "say", "-v", "?", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=10)
        voices: list[VoiceInfo] = []
        for line in stdout.decode("utf-8", "replace").splitlines():
            match = _VOICE_LINE.match(line)
            if not match:
                continue
            name = match.group("name").strip()
            base_name = name.split(" (")[0]
            locale = match.group("locale")
            if base_name in _NOVELTY or not locale.startswith("en_"):
                continue
            voices.append(VoiceInfo(id=name, display_name=name, language=locale.replace("_", "-")))
        return voices

    async def synthesize(self, text: str, voice: str | None, options: SpeechOptions) -> SynthesizedAudio:
        if not self.available():
            raise ProviderError("macOS speech is not available.", code="not_installed", provider=NAME)
        chosen = voice or self.voice
        if not _VOICE_NAME.match(chosen):
            raise ProviderError("Invalid voice name.", code="voice_not_found", provider=NAME)
        started = time.perf_counter()
        text_fd, text_name = tempfile.mkstemp(suffix=".txt", dir=self._tmp_root)
        out_path = Path(text_name).with_suffix(".wav")
        process: asyncio.subprocess.Process | None = None
        try:
            with os.fdopen(text_fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            rate = str(int(_BASE_WORDS_PER_MINUTE * options.speed))
            process = await asyncio.create_subprocess_exec(
                "say",
                "-v",
                chosen,
                "-r",
                rate,
                "--file-format=WAVE",
                f"--data-format=LEI16@{SAMPLE_RATE}",
                "-o",
                str(out_path),
                "-f",
                text_name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(process.communicate(), timeout=options.timeout_s)
            except TimeoutError as exc:
                raise ProviderError(
                    "Speech synthesis took too long.", code="timeout", provider=NAME, retryable=True
                ) from exc
            if process.returncode != 0:
                raise ProviderError(
                    f"`say` failed: {stderr.decode('utf-8', 'replace')[:200]}",
                    code="engine_failed",
                    provider=NAME,
                    retryable=True,
                )
            with wave.open(io.BytesIO(out_path.read_bytes()), "rb") as wav:
                pcm = wav.readframes(wav.getnframes())
                rate_hz = wav.getframerate()
        finally:
            if process is not None and process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            Path(text_name).unlink(missing_ok=True)
            out_path.unlink(missing_ok=True)
        return SynthesizedAudio(
            pcm=pcm, sample_rate=rate_hz, processing_ms=(time.perf_counter() - started) * 1000, text=text
        )

    async def aclose(self) -> None:
        shutil.rmtree(self._tmp_root, ignore_errors=True)
