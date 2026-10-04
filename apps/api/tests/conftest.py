from __future__ import annotations

import math
import os
import struct
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import REPO_ROOT, Settings
from app.main import create_app

# Never let a developer's environment or .env leak into tests.
for _name in list(os.environ):
    if _name.upper() in {f.upper() for f in Settings.model_fields}:
        os.environ.pop(_name)


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "database_url": f"sqlite:///{tmp_path / 'test.db'}",
        "enable_fake_providers": True,
        "llm_provider": "fake",
        "stt_provider": "fake",
        "tts_provider": "fake",
        "scenarios_dir": REPO_ROOT / "scenarios",
        "models_dir": tmp_path / "models",
        "log_level": "WARNING",
        "allowed_hosts": ["localhost", "127.0.0.1", "testserver"],
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app, headers={"X-SpeakMate-Client": "test"}) as test_client:
        yield test_client


@pytest.fixture
def container(client: TestClient) -> Any:
    return client.app.state.container  # type: ignore[attr-defined]


def tone_pcm(seconds: float, freq: float = 220.0, amplitude: int = 8000, rate: int = 16000) -> bytes:
    """A clearly audible tone (passes the silence check)."""
    count = int(seconds * rate)
    return b"".join(
        struct.pack("<h", int(amplitude * math.sin(2 * math.pi * freq * i / rate))) for i in range(count)
    )


def silence_pcm(seconds: float, rate: int = 16000) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


def create_session(
    client: TestClient, scenario_id: str = "casual-coffee-chat", **settings: Any
) -> dict[str, Any]:
    response = client.post("/api/v1/sessions", json={"scenario_id": scenario_id, "settings": settings})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def wait_for(predicate: Any, timeout: float = 5.0, interval: float = 0.05) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not met in time")
