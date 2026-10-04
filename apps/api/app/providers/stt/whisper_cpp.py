"""whisper.cpp adapter (local speech recognition).

Runs the `whisper-cli` binary per turn with a fixed argument vector (no shell).
Measured on an M4: ~0.3 s for a 6 s utterance with ggml-base.en, model load
included, because the OS keeps the model file cached between turns.

Temporary WAV/JSON files live in a private directory and are always deleted.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from app.providers.audio.pcm import pcm_to_wav
from app.providers.base import (
    AudioInput,
    ProviderCapabilities,
    ProviderError,
    ProviderHealth,
    TranscriptionOptions,
    TranscriptionResult,
    TranscriptSegment,
)

NAME = "whisper_cpp"
INSTALL_HINT = "Install whisper.cpp with `brew install whisper-cpp`, or set WHISPER_CPP_BINARY."
MODEL_HINT = "Download a model with `python3 scripts/models.py download whisper-base.en`."


class WhisperCppProvider:
    name = NAME

    def __init__(self, binary: str, model_path: Path, threads: int = 4) -> None:
        self.binary = binary
        self.model_path = model_path
        self.threads = threads
        self._tmp_root = Path(tempfile.mkdtemp(prefix="speakmate-stt-"))
        os.chmod(self._tmp_root, 0o700)
        # whisper.cpp uses the GPU; one transcription at a time keeps latency predictable.
        self._lock = asyncio.Lock()

    @property
    def english_only(self) -> bool:
        return ".en." in self.model_path.name or self.model_path.name.endswith(".en.bin")

    def _resolve_binary(self) -> str | None:
        if os.sep in self.binary:
            path = Path(self.binary).expanduser()
            return str(path) if path.is_file() and os.access(path, os.X_OK) else None
        found = shutil.which(self.binary) or shutil.which(
            self.binary, path="/opt/homebrew/bin:/usr/local/bin"
        )
        return found

    def capabilities(self) -> ProviderCapabilities:
        limitations = [
            "Turn-based: audio is transcribed after you finish speaking (no live partial transcript).",
            "Whisper often omits hesitation sounds such as “um” and “uh”, so filler counts are an undercount.",
        ]
        if self.english_only:
            limitations.append(
                "This model understands English only. Use a multilingual model for other languages."
            )
        return ProviderCapabilities(
            kind="stt",
            provider=NAME,
            display_name="whisper.cpp",
            locality="local",
            model=self.model_path.name,
            streaming_input=False,
            streaming_output=False,
            languages=["en"] if self.english_only else ["multilingual"],
            input_formats=["pcm_s16le_16khz_mono", "wav"],
            sample_rate=16_000,
            limitations=limitations,
        )

    async def health_check(self) -> ProviderHealth:
        binary = self._resolve_binary()
        if binary is None:
            return ProviderHealth(
                status="unavailable",
                message=f"The whisper.cpp program ({self.binary}) was not found.",
                recovery=INSTALL_HINT,
            )
        if not self.model_path.is_file():
            return ProviderHealth(
                status="not_configured",
                message=f"The speech model file is missing: {self.model_path.name}.",
                recovery=MODEL_HINT,
                details={"binary": binary},
            )
        size = self.model_path.stat().st_size
        if size < 10_000_000:
            return ProviderHealth(
                status="unavailable",
                message="The speech model file looks incomplete.",
                recovery=MODEL_HINT,
            )
        return ProviderHealth(
            status="ready",
            message=f"whisper.cpp is installed with {self.model_path.name}.",
            details={"binary": binary, "model": self.model_path.name, "model_bytes": size},
        )

    async def transcribe(self, audio: AudioInput, options: TranscriptionOptions) -> TranscriptionResult:
        binary = self._resolve_binary()
        if binary is None:
            raise ProviderError(
                "whisper.cpp is not installed.", code="not_installed", provider=NAME, recovery=INSTALL_HINT
            )
        if not self.model_path.is_file():
            raise ProviderError(
                "The speech model file is missing.", code="model_missing", provider=NAME, recovery=MODEL_HINT
            )
        language = options.language
        if self.english_only and language not in ("en", "auto"):
            raise ProviderError(
                "The installed speech model only understands English.",
                code="language_unsupported",
                provider=NAME,
                recovery="Download the multilingual model (whisper-base) or practise in English.",
            )
        if self.english_only:
            language = "en"

        async with self._lock:
            return await self._run(binary, audio, language, options)

    async def _run(
        self, binary: str, audio: AudioInput, language: str, options: TranscriptionOptions
    ) -> TranscriptionResult:
        fd, wav_name = tempfile.mkstemp(suffix=".wav", dir=self._tmp_root)
        wav_path = Path(wav_name)
        out_base = wav_path.with_suffix("")
        json_path = out_base.with_suffix(".json")
        started = time.perf_counter()
        process: asyncio.subprocess.Process | None = None
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(pcm_to_wav(audio.pcm, audio.sample_rate))
            args = [
                binary,
                "-m",
                str(self.model_path),
                "-f",
                str(wav_path),
                "-l",
                language,
                "-t",
                str(self.threads),
                "-np",
                "-oj",
                "-of",
                str(out_base),
            ]
            if options.prompt:
                args += ["--prompt", options.prompt[:400]]
            process = await asyncio.create_subprocess_exec(
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(process.communicate(), timeout=options.timeout_s)
            except TimeoutError as exc:
                raise ProviderError(
                    "Speech recognition took too long.",
                    code="timeout",
                    provider=NAME,
                    retryable=True,
                    recovery="Try a shorter answer, or choose a smaller speech model in Settings.",
                ) from exc
            if process.returncode != 0:
                tail = stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
                raise ProviderError(
                    f"whisper.cpp failed (exit {process.returncode}): {' '.join(tail)[:300]}",
                    code="engine_failed",
                    provider=NAME,
                    retryable=True,
                )
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ProviderError(
                "whisper.cpp produced unreadable output.", code="bad_response", provider=NAME
            ) from exc
        finally:
            if process is not None and process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                with contextlib.suppress(Exception):
                    await process.wait()
            wav_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)

        segments = [
            TranscriptSegment(
                start_ms=int((seg.get("offsets") or {}).get("from", 0)),
                end_ms=int((seg.get("offsets") or {}).get("to", 0)),
                text=str(seg.get("text", "")).strip(),
            )
            for seg in data.get("transcription", [])
        ]
        text = " ".join(s.text for s in segments if s.text).strip()
        return TranscriptionResult(
            text=text,
            segments=segments,
            language=(data.get("result") or {}).get("language", language),
            audio_duration_ms=audio.duration_ms,
            processing_ms=(time.perf_counter() - started) * 1000,
        )

    async def aclose(self) -> None:
        shutil.rmtree(self._tmp_root, ignore_errors=True)
