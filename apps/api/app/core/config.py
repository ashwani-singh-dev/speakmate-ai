"""Validated application settings.

All configuration comes from environment variables (optionally a git-ignored `.env`
file at the repository root). Relative paths are resolved against the repository
root so the API behaves the same whichever directory it is started from.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]
API_ROOT = Path(__file__).resolve().parents[2]

LlmProviderName = Literal["ollama", "openai_compatible", "anthropic", "fake"]
SttProviderName = Literal["whisper_cpp", "openai", "fake"]
TtsProviderName = Literal["piper", "macos_say", "openai", "fake", "none"]


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -------------------------------------------------------------
    app_env: Literal["development", "test", "production"] = "development"
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8765, ge=1, le=65535)
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    allowed_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]
    database_url: str = "sqlite:///./data/speakmate.db"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_sensitive_content: bool = False
    owner_id: str = Field(default="local", pattern=r"^[a-z0-9_-]{1,64}$")
    # Apply database migrations on startup (set false if you run `alembic upgrade head` yourself).
    auto_migrate: bool = True

    # --- Mode ----------------------------------------------------------------------
    # local: cloud adapters can never be selected. hybrid: individually configured
    # cloud adapters may be selected after explicit in-app consent.
    ai_mode: Literal["local", "hybrid"] = "local"

    # --- Language model ------------------------------------------------------------
    llm_provider: LlmProviderName = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = Field(default="llama3.2:latest", min_length=1, max_length=200)
    ollama_keep_alive: str = Field(default="10m", pattern=r"^-?\d+(ms|s|m|h)?$")
    llm_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    llm_max_response_tokens: int = Field(default=220, ge=16, le=4096)
    llm_feedback_max_tokens: int = Field(default=1400, ge=128, le=8192)
    llm_first_token_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    llm_timeout_seconds: float = Field(default=90.0, gt=0, le=900)

    # --- Speech-to-text ------------------------------------------------------------
    stt_provider: SttProviderName = "whisper_cpp"
    whisper_cpp_binary: str = "whisper-cli"
    stt_model_path: Path = Path("./models/whisper/ggml-base.en.bin")
    stt_language: str = Field(default="en", pattern=r"^(auto|[a-z]{2,3})$")
    stt_threads: int = Field(default=4, ge=1, le=16)
    stt_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    # --- Text-to-speech ------------------------------------------------------------
    tts_provider: TtsProviderName = "piper"
    tts_model_path: Path = Path("./models/piper/en_US-ljspeech-medium.onnx")
    macos_say_voice: str = Field(default="Samantha", pattern=r"^[\w .()'-]{1,64}$")
    tts_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    # --- Limits --------------------------------------------------------------------
    max_turn_audio_seconds: int = Field(default=60, ge=5, le=300)
    min_turn_audio_ms: int = Field(default=300, ge=50, le=5000)
    max_transcript_chars: int = Field(default=4000, ge=200, le=50_000)
    max_text_input_chars: int = Field(default=2000, ge=50, le=20_000)
    max_history_turns: int = Field(default=16, ge=2, le=200)
    # Spoken replies are capped at a sentence boundary (about 45 words, ~12 s of speech),
    # like a real conversational turn. Small local models tend to over-talk without it.
    max_response_chars: int = Field(default=260, ge=100, le=10_000)
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024)
    max_live_connections: int = Field(default=4, ge=1, le=64)

    # --- Optional cloud providers ---------------------------------------------------
    cloud_llm_provider: Literal["none", "openai_compatible", "anthropic"] = "none"
    cloud_stt_provider: Literal["none", "openai"] = "none"
    cloud_tts_provider: Literal["none", "openai"] = "none"
    anthropic_api_key: SecretStr | None = None
    # Any current Claude model ID. Smaller models (e.g. claude-haiku-4-5) reply faster.
    anthropic_model: str = "claude-opus-5-5"
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_llm_model: str = "gpt-4o-mini"
    openai_stt_model: str = "gpt-4o-mini-transcribe"
    openai_tts_model: str = "gpt-4o-mini-tts"
    openai_tts_voice: str = "alloy"

    # --- Testing --------------------------------------------------------------------
    enable_fake_providers: bool = False

    # --- Paths ----------------------------------------------------------------------
    models_dir: Path = Path("./models")
    scenarios_dir: Path = Path("./scenarios")

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _csv(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("cors_origins")
    @classmethod
    def _validate_origins(cls, value: list[str]) -> list[str]:
        for origin in value:
            parsed = urlparse(origin)
            if origin == "*" or parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(f"CORS origin must be an explicit http(s) origin, got {origin!r}")
        return value

    @field_validator("ollama_base_url", "openai_base_url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError(f"Expected an http(s) URL, got {value!r}")
        return value.rstrip("/")

    @field_validator("database_url")
    @classmethod
    def _validate_db(cls, value: str) -> str:
        if not value.startswith(("sqlite:///", "postgresql")):
            raise ValueError("DATABASE_URL must be a sqlite:/// or postgresql URL")
        return value

    @model_validator(mode="after")
    def _resolve_paths(self) -> Settings:
        for name in ("stt_model_path", "tts_model_path", "models_dir", "scenarios_dir"):
            path: Path = getattr(self, name)
            if not path.is_absolute():
                object.__setattr__(self, name, (REPO_ROOT / path).resolve())
        if self.database_url.startswith("sqlite:///") and not self.database_url.startswith("sqlite:////"):
            relative = self.database_url.removeprefix("sqlite:///")
            if relative != ":memory:":
                absolute = (REPO_ROOT / relative).resolve()
                object.__setattr__(self, "database_url", f"sqlite:///{absolute}")
        if self.ai_mode == "local" and self.llm_provider in ("openai_compatible", "anthropic"):
            raise ValueError("LLM_PROVIDER is a cloud provider but AI_MODE=local. Use AI_MODE=hybrid.")
        if self.ai_mode == "local" and self.stt_provider == "openai":
            raise ValueError("STT_PROVIDER is a cloud provider but AI_MODE=local. Use AI_MODE=hybrid.")
        if self.ai_mode == "local" and self.tts_provider == "openai":
            raise ValueError("TTS_PROVIDER is a cloud provider but AI_MODE=local. Use AI_MODE=hybrid.")
        if not self.enable_fake_providers and "fake" in (
            self.llm_provider,
            self.stt_provider,
            self.tts_provider,
        ):
            raise ValueError("Fake providers require ENABLE_FAKE_PROVIDERS=true (testing only).")
        return self

    @property
    def sqlite_path(self) -> Path | None:
        if self.database_url.startswith("sqlite:///"):
            raw = self.database_url.removeprefix("sqlite:///")
            return None if raw == ":memory:" else Path(raw)
        return None

    @property
    def bind_is_loopback(self) -> bool:
        return is_loopback_host(self.api_host)

    @property
    def max_turn_audio_bytes(self) -> int:
        # 16 kHz, mono, 16-bit PCM
        return self.max_turn_audio_seconds * 16_000 * 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
