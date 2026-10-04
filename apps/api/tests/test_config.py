from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import REPO_ROOT, Settings, is_loopback_host
from tests.conftest import make_settings


def test_defaults_are_local_and_loopback(tmp_path: Path) -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.ai_mode == "local"
    assert settings.api_host == "127.0.0.1"
    assert settings.bind_is_loopback
    assert settings.llm_provider == "ollama"
    assert not settings.enable_fake_providers


def test_relative_paths_resolve_against_repo_root() -> None:
    settings = Settings(_env_file=None, database_url="sqlite:///./data/x.db")  # type: ignore[call-arg]
    assert settings.database_url == f"sqlite:///{(REPO_ROOT / 'data' / 'x.db').resolve()}"
    assert settings.stt_model_path.is_absolute()
    assert settings.stt_model_path.is_relative_to(REPO_ROOT)


def test_cloud_provider_rejected_in_local_mode(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="AI_MODE=local"):
        make_settings(
            tmp_path,
            llm_provider="anthropic",
            enable_fake_providers=False,
            stt_provider="whisper_cpp",
            tts_provider="piper",
        )


def test_fake_providers_require_explicit_flag(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="ENABLE_FAKE_PROVIDERS"):
        make_settings(tmp_path, enable_fake_providers=False)


def test_wildcard_cors_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="explicit"):
        make_settings(tmp_path, cors_origins="*")


def test_csv_lists_parse(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        cors_origins="http://localhost:3000, http://127.0.0.1:3000",
        allowed_hosts="localhost,127.0.0.1",
    )
    assert settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]
    assert settings.allowed_hosts == ["localhost", "127.0.0.1"]


def test_invalid_ollama_url_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        make_settings(tmp_path, ollama_base_url="ftp://somewhere")


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),
        ("192.168.1.4", False),
        (None, False),
    ],
)
def test_loopback_detection(host: str | None, expected: bool) -> None:
    assert is_loopback_host(host) is expected
