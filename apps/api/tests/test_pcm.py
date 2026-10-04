from __future__ import annotations

import io
import wave

import pytest

from app.providers.audio.pcm import (
    AudioValidationError,
    analyse,
    clean_transcript,
    pcm_to_wav,
    validate_pcm,
    wav_to_pcm16k,
)
from tests.conftest import silence_pcm, tone_pcm


def test_silence_is_detected() -> None:
    stats = analyse(silence_pcm(2))
    assert stats.likely_silent
    assert stats.voiced_ms == 0


def test_tone_is_voiced() -> None:
    stats = analyse(silence_pcm(0.5) + tone_pcm(1.0) + silence_pcm(0.5))
    assert not stats.likely_silent
    assert 800 <= stats.voiced_ms <= 1100
    assert stats.peak_dbfs > -20


def test_validate_rejects_short_long_and_odd() -> None:
    with pytest.raises(AudioValidationError) as short:
        validate_pcm(tone_pcm(0.1), min_ms=300, max_bytes=10**6)
    assert short.value.code == "audio_too_short"
    with pytest.raises(AudioValidationError) as long:
        validate_pcm(tone_pcm(2), min_ms=300, max_bytes=1000)
    assert long.value.code == "audio_too_long"
    with pytest.raises(AudioValidationError):
        validate_pcm(b"\x00\x00\x00", min_ms=0, max_bytes=10**6)


def test_wav_roundtrip_and_resample() -> None:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x10\x00\x10\x00" * 48000)  # 1 s stereo
    pcm = wav_to_pcm16k(buffer.getvalue(), max_bytes=10**7)
    assert len(pcm) == 16000 * 2
    assert pcm_to_wav(pcm)[:4] == b"RIFF"


def test_wav_validation_rejects_non_wav() -> None:
    with pytest.raises(AudioValidationError):
        wav_to_pcm16k(b"ID3" + b"\x00" * 100, max_bytes=10**6)


def test_clean_transcript_removes_annotations_and_silence_hallucinations() -> None:
    assert clean_transcript("[BLANK_AUDIO]") == ""
    assert clean_transcript(" (music) Hello there [ Silence ]") == "Hello there"
    quiet = analyse(silence_pcm(1) + tone_pcm(0.2))
    assert clean_transcript("Thank you.", quiet) == ""
    loud = analyse(tone_pcm(2))
    assert clean_transcript("Thank you.", loud) == "Thank you."
