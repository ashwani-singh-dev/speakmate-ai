"""PCM/WAV helpers: validation, conversion and simple signal analysis.

The browser sends mono 16 kHz signed 16-bit PCM. These helpers validate that
format, wrap it as WAV for engines that need files, and detect silent input
before spending time on speech recognition.
"""

from __future__ import annotations

import io
import re
import wave
from dataclasses import dataclass

import numpy as np

TARGET_RATE = 16_000
_FRAME_MS = 20

# Annotations whisper.cpp emits for non-speech, e.g. [BLANK_AUDIO], (music), [ Silence ].
_ANNOTATION = re.compile(r"\[[^\]]{0,40}\]|\((?:[^)]{0,30})\)|\*[^*]{0,30}\*")
# Phrases Whisper commonly hallucinates on silence or noise. Only treated as empty
# when the audio analysis also found very little speech energy.
_SILENCE_HALLUCINATIONS = {
    "you",
    "thank you",
    "thank you.",
    "thanks for watching!",
    "thanks for watching.",
    "bye.",
    "bye",
    ".",
}


class AudioValidationError(ValueError):
    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class SignalStats:
    duration_ms: int
    peak_dbfs: float
    rms_dbfs: float
    voiced_ms: int

    @property
    def likely_silent(self) -> bool:
        return self.peak_dbfs < -50.0 or self.voiced_ms < 150


def validate_pcm(pcm: bytes, *, min_ms: int, max_bytes: int) -> None:
    if len(pcm) % 2 != 0:
        raise AudioValidationError("Audio data is not 16-bit PCM.", "invalid_audio_format")
    if len(pcm) > max_bytes:
        raise AudioValidationError("The recording is longer than the allowed limit.", "audio_too_long")
    duration_ms = len(pcm) / 2 / TARGET_RATE * 1000
    if duration_ms < min_ms:
        raise AudioValidationError("The recording was too short to understand.", "audio_too_short")


def analyse(pcm: bytes, sample_rate: int = TARGET_RATE) -> SignalStats:
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size == 0:
        return SignalStats(0, -120.0, -120.0, 0)
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(samples**2)))
    frame = max(1, sample_rate * _FRAME_MS // 1000)
    usable = samples[: samples.size - samples.size % frame]
    voiced_frames = 0
    if usable.size:
        frames = usable.reshape(-1, frame)
        frame_rms = np.sqrt(np.mean(frames**2, axis=1))
        # Adaptive threshold: well above the quietest 10% of frames (noise floor), clamped to
        # [-45, -35] dBFS. The upper clamp matters: in continuous speech with no pauses the
        # "noise floor" is speech itself, and an unclamped threshold would call it silence.
        noise_floor = float(np.percentile(frame_rms, 10))
        threshold = min(max(noise_floor * 3.0, 10 ** (-45 / 20)), 10 ** (-35 / 20))
        voiced_frames = int(np.sum(frame_rms > threshold))
    return SignalStats(
        duration_ms=int(samples.size / sample_rate * 1000),
        peak_dbfs=_dbfs(peak),
        rms_dbfs=_dbfs(rms),
        voiced_ms=voiced_frames * _FRAME_MS,
    )


def _dbfs(value: float) -> float:
    return float(20 * np.log10(value)) if value > 1e-6 else -120.0


def pcm_to_wav(pcm: bytes, sample_rate: int = TARGET_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def wav_to_pcm16k(data: bytes, *, max_bytes: int) -> bytes:
    """Validate an uploaded WAV and convert it to mono 16 kHz PCM."""
    if len(data) > max_bytes + 4096:
        raise AudioValidationError("The audio file is too large.", "audio_too_long")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioValidationError("Only WAV audio is supported.", "invalid_audio_format")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise AudioValidationError("The WAV file could not be read.", "invalid_audio_format") from exc
    if width != 2:
        raise AudioValidationError("Only 16-bit WAV audio is supported.", "invalid_audio_format")
    if not 8_000 <= rate <= 96_000 or channels not in (1, 2):
        raise AudioValidationError("Unsupported WAV sample rate or channel count.", "invalid_audio_format")
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float64)
    if channels == 2:
        samples = samples.reshape(-1, 2).mean(axis=1)
    if rate != TARGET_RATE and samples.size:
        target_len = int(samples.size * TARGET_RATE / rate)
        x_old = np.linspace(0.0, 1.0, num=samples.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        samples = np.interp(x_new, x_old, samples)
    return np.clip(samples, -32768, 32767).astype("<i2").tobytes()


def clean_transcript(text: str, stats: SignalStats | None = None) -> str:
    """Strip non-speech annotations and drop likely silence hallucinations."""
    cleaned = _ANNOTATION.sub(" ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not re.search(r"[A-Za-z0-9À-￿]", cleaned):
        return ""
    if stats is not None and stats.voiced_ms < 400 and cleaned.lower() in _SILENCE_HALLUCINATIONS:
        return ""
    return cleaned
