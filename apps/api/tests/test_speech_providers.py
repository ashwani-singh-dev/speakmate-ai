from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from app.providers.base import AudioInput, ProviderError, SpeechOptions, TranscriptionOptions
from app.providers.stt.whisper_cpp import WhisperCppProvider
from app.providers.tts.macos_say import MacOsSayProvider
from app.providers.tts.piper import PiperProvider
from tests.conftest import tone_pcm

FAKE_WHISPER = """#!/bin/sh
# Minimal stand-in for whisper-cli: records its argv and writes a JSON transcript.
OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    -of) OUT="$2"; shift ;;
  esac
  echo "$1" >> "{argv_log}"
  shift
done
{body}
"""


def fake_whisper(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "whisper-cli"
    argv_log = tmp_path / "argv.log"
    script.write_text(FAKE_WHISPER.replace("{argv_log}", str(argv_log)).replace("{body}", body))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def model_file(tmp_path: Path, name: str = "ggml-base.en.bin") -> Path:
    path = tmp_path / name
    path.write_bytes(b"\0" * 11_000_000)
    return path


TRANSCRIPT = json.dumps(
    {
        "result": {"language": "en"},
        "transcription": [
            {"offsets": {"from": 120, "to": 1800}, "text": " Hello there,"},
            {"offsets": {"from": 1800, "to": 2900}, "text": " nice to meet you."},
        ],
    }
)


async def test_whisper_transcribes_and_cleans_up(tmp_path: Path) -> None:
    binary = fake_whisper(tmp_path, f"cat > \"$OUT.json\" <<'EOF'\n{TRANSCRIPT}\nEOF")
    provider = WhisperCppProvider(str(binary), model_file(tmp_path), threads=2)
    result = await provider.transcribe(
        AudioInput(tone_pcm(3)), TranscriptionOptions(prompt="Umm, let me think.")
    )
    assert result.text == "Hello there, nice to meet you."
    assert result.speech_span_ms == 2780
    assert result.audio_duration_ms == 3000
    argv = (tmp_path / "argv.log").read_text().split("\n")
    assert "-l" in argv and "en" in argv and "--prompt" in argv
    assert list(provider._tmp_root.iterdir()) == []  # temp WAV and JSON removed
    await provider.aclose()
    assert not provider._tmp_root.exists()


async def test_whisper_failure_is_retryable_error(tmp_path: Path) -> None:
    binary = fake_whisper(tmp_path, "echo 'failed to load model' >&2; exit 3")
    provider = WhisperCppProvider(str(binary), model_file(tmp_path))
    with pytest.raises(ProviderError) as exc:
        await provider.transcribe(AudioInput(tone_pcm(1)), TranscriptionOptions())
    assert exc.value.code == "engine_failed"
    assert "failed to load model" in exc.value.message
    assert list(provider._tmp_root.iterdir()) == []


async def test_whisper_timeout_kills_process(tmp_path: Path) -> None:
    binary = fake_whisper(tmp_path, "sleep 10")
    provider = WhisperCppProvider(str(binary), model_file(tmp_path))
    with pytest.raises(ProviderError) as exc:
        await provider.transcribe(AudioInput(tone_pcm(1)), TranscriptionOptions(timeout_s=0.3))
    assert exc.value.code == "timeout"
    assert list(provider._tmp_root.iterdir()) == []


async def test_whisper_health_missing_binary_and_model(tmp_path: Path) -> None:
    missing_binary = WhisperCppProvider(str(tmp_path / "nope"), model_file(tmp_path))
    health = await missing_binary.health_check()
    assert health.status == "unavailable"
    assert "brew install whisper-cpp" in (health.recovery or "")
    binary = fake_whisper(tmp_path, "exit 0")
    missing_model = WhisperCppProvider(str(binary), tmp_path / "ggml-missing.bin")
    health = await missing_model.health_check()
    assert health.status == "not_configured"
    assert "scripts/models.py" in (health.recovery or "")


async def test_english_only_model_rejects_other_languages(tmp_path: Path) -> None:
    binary = fake_whisper(tmp_path, "exit 0")
    provider = WhisperCppProvider(str(binary), model_file(tmp_path))
    assert provider.capabilities().languages == ["en"]
    with pytest.raises(ProviderError) as exc:
        await provider.transcribe(AudioInput(tone_pcm(1)), TranscriptionOptions(language="es"))
    assert exc.value.code == "language_unsupported"


async def test_piper_rejects_path_traversal_and_reports_missing_voice(tmp_path: Path) -> None:
    provider = PiperProvider(tmp_path / "piper" / "en_US-test-medium.onnx", tmp_path / "piper")
    with pytest.raises(ProviderError) as exc:
        provider._voice_path("../../etc/passwd")
    assert exc.value.code == "voice_not_found"
    health = await provider.health_check()
    assert health.status in ("not_configured", "unavailable")


async def test_piper_lists_only_complete_voices(tmp_path: Path) -> None:
    voices = tmp_path / "piper"
    voices.mkdir()
    (voices / "en_US-ok-medium.onnx").write_bytes(b"x")
    (voices / "en_US-ok-medium.onnx.json").write_text("{}")
    (voices / "en_US-partial-medium.onnx").write_bytes(b"x")
    provider = PiperProvider(voices / "en_US-ok-medium.onnx", voices)
    assert [v.id for v in await provider.list_voices()] == ["en_US-ok-medium"]


@pytest.mark.skipif(sys.platform != "darwin" or not MacOsSayProvider.available(), reason="macOS only")
async def test_macos_say_synthesises_text_starting_with_dash() -> None:
    provider = MacOsSayProvider("Samantha")
    audio = await provider.synthesize("-v not an option. Hello.", None, SpeechOptions())
    assert audio.sample_rate == 22050
    assert audio.duration_ms > 300
    voices = await provider.list_voices()
    assert all(v.language and v.language.startswith("en") for v in voices)
    assert not any(v.id in ("Bubbles", "Bells") for v in voices)
    await provider.aclose()
