"""ProviderRegistry — the single place that knows which concrete adapters exist.

Rules enforced here:
* AI_MODE=local → cloud adapters are never constructed or selectable.
* Cloud adapters additionally need a credential and recorded user consent.
* Fake adapters exist only when ENABLE_FAKE_PROVIDERS=true.
* There is never an automatic fallback: an unhealthy provider surfaces an error.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import ForbiddenError, ValidationFailed
from app.providers.base import (
    LanguageModelProvider,
    Locality,
    ProviderCapabilities,
    ProviderHealth,
    ProviderKind,
    SpeechToTextProvider,
    TextToSpeechProvider,
)

logger = logging.getLogger(__name__)

WHISPER_MODEL_FILE = re.compile(r"^ggml-[A-Za-z0-9._-]+\.bin$")
CONSENT_NOTICE_VERSION = "2026-10-1"


@dataclass(frozen=True, slots=True)
class Selection:
    provider: str
    model: str | None = None
    voice: str | None = None


class SelectionStore(Protocol):
    def load(self) -> dict[str, Selection]: ...
    def save(self, kind: str, selection: Selection) -> None: ...


class ConsentStore(Protocol):
    def has_consent(self, kind: str, provider: str) -> bool: ...
    def grant(self, kind: str, provider: str, notice_version: str) -> None: ...
    def revoke(self, kind: str, provider: str) -> None: ...


class CredentialLookup(Protocol):
    def has(self, name: str) -> bool: ...
    def get(self, name: str) -> str | None: ...


@dataclass(frozen=True, slots=True)
class AdapterSpec:
    kind: ProviderKind
    name: str
    display_name: str
    locality: Locality
    description: str
    data_sent: tuple[str, ...] = ()
    credential: str | None = None


class ProviderOption(BaseModel):
    kind: ProviderKind
    provider: str
    display_name: str
    description: str
    locality: Locality
    available: bool
    unavailable_reason: str | None = None
    requires_consent: bool = False
    consented: bool = False
    data_sent: list[str] = []
    selected: bool = False


class ProviderStatus(BaseModel):
    kind: ProviderKind
    provider: str
    display_name: str
    locality: Locality
    model: str | None = None
    voice: str | None = None
    health: ProviderHealth
    capabilities: ProviderCapabilities


class DataFlow(BaseModel):
    kind: ProviderKind
    provider: str
    locality: Locality
    data_sent: list[str]


class PrivacySummary(BaseModel):
    level: Locality
    ai_mode: str
    flows: list[DataFlow]
    audio_persisted: bool = False
    transcripts_persisted: bool = True


ADAPTERS: tuple[AdapterSpec, ...] = (
    AdapterSpec("llm", "ollama", "Ollama", "local", "Runs open models on this Mac through the Ollama app."),
    AdapterSpec("llm", "fake", "Test provider", "test", "Deterministic replies for automated tests."),
    AdapterSpec(
        "stt", "whisper_cpp", "whisper.cpp", "local", "Whisper speech recognition running on this Mac."
    ),
    AdapterSpec("stt", "fake", "Test provider", "test", "Fixed transcripts for automated tests."),
    AdapterSpec("tts", "piper", "Piper", "local", "Neural voices running on this Mac."),
    AdapterSpec("tts", "macos_say", "macOS speech", "local", "Built-in macOS system voices. No download."),
    AdapterSpec("tts", "none", "Text only", "local", "Replies are shown as text and not spoken."),
    AdapterSpec("tts", "fake", "Test provider", "test", "Tone audio for automated tests."),
)

# Optional cloud adapters. Offered only with AI_MODE=hybrid, when enabled by CLOUD_*_PROVIDER,
# with a configured credential and the user's explicit consent.
CLOUD_ADAPTERS: tuple[AdapterSpec, ...] = (
    AdapterSpec(
        "llm",
        "anthropic",
        "Anthropic Claude",
        "cloud",
        "Claude models through the Anthropic API.",
        data_sent=("conversation transcripts", "scenario and coaching prompts"),
        credential="ANTHROPIC_API_KEY",
    ),
    AdapterSpec(
        "llm",
        "openai_compatible",
        "OpenAI-compatible API",
        "cloud",
        "OpenAI or any service with the same chat-completions API.",
        data_sent=("conversation transcripts", "scenario and coaching prompts"),
        credential="OPENAI_API_KEY",
    ),
    AdapterSpec(
        "stt",
        "openai",
        "OpenAI transcription",
        "cloud",
        "Speech recognition through the OpenAI API.",
        data_sent=("your recorded audio for each turn",),
        credential="OPENAI_API_KEY",
    ),
    AdapterSpec(
        "tts",
        "openai",
        "OpenAI speech",
        "cloud",
        "Voices through the OpenAI API.",
        data_sent=("your partner's reply text",),
        credential="OPENAI_API_KEY",
    ),
)


class ProviderRegistry:
    def __init__(
        self,
        settings: Settings,
        selections: SelectionStore,
        consents: ConsentStore,
        credentials: CredentialLookup,
        extra_adapters: tuple[AdapterSpec, ...] = (),
        factories: dict[tuple[str, str], Callable[[Selection], Any]] | None = None,
    ) -> None:
        self.settings = settings
        self._selections_store = selections
        self._consents = consents
        self._credentials = credentials
        self._specs: dict[tuple[str, str], AdapterSpec] = {
            (s.kind, s.name): s for s in (*ADAPTERS, *CLOUD_ADAPTERS, *extra_adapters)
        }
        self._extra_factories = factories or {}
        self._instances: dict[str, tuple[Selection, Any]] = {}
        self._overrides: dict[str, Any] = {}
        self._selections: dict[str, Selection] = {}
        self._lock = asyncio.Lock()
        self.reload_selections()

    # --- selection ----------------------------------------------------------------------

    def default_selection(self, kind: ProviderKind) -> Selection:
        s = self.settings
        if kind == "llm":
            return Selection(s.llm_provider, model=s.ollama_model if s.llm_provider == "ollama" else None)
        if kind == "stt":
            model = s.stt_model_path.name if s.stt_provider == "whisper_cpp" else None
            return Selection(s.stt_provider, model=model)
        voice = None
        if s.tts_provider == "piper":
            voice = s.tts_model_path.name.removesuffix(".onnx")
        elif s.tts_provider == "macos_say":
            voice = s.macos_say_voice
        return Selection(s.tts_provider, voice=voice)

    def reload_selections(self) -> None:
        stored = self._selections_store.load()
        for kind in ("llm", "stt", "tts"):
            chosen = stored.get(kind)
            if chosen is not None and self._is_selectable(kind, chosen.provider)[0]:
                self._selections[kind] = chosen
            else:
                if chosen is not None:
                    logger.warning(
                        "stored_provider_not_selectable", extra={"kind": kind, "provider": chosen.provider}
                    )
                self._selections[kind] = self.default_selection(kind)

    def selection(self, kind: ProviderKind) -> Selection:
        return self._selections[kind]

    def _is_selectable(self, kind: str, provider: str) -> tuple[bool, str | None]:
        spec = self._specs.get((kind, provider))
        if spec is None:
            return False, "Unknown provider."
        if spec.locality == "test" and not self.settings.enable_fake_providers:
            return False, "Test providers are only available when ENABLE_FAKE_PROVIDERS=true."
        if spec.locality == "cloud":
            if self.settings.ai_mode != "hybrid":
                return False, "Cloud providers are disabled because AI_MODE=local."
            enabled = {
                "llm": self.settings.cloud_llm_provider,
                "stt": self.settings.cloud_stt_provider,
                "tts": self.settings.cloud_tts_provider,
            }[kind]
            if spec in CLOUD_ADAPTERS and enabled != provider:
                env = {"llm": "CLOUD_LLM_PROVIDER", "stt": "CLOUD_STT_PROVIDER", "tts": "CLOUD_TTS_PROVIDER"}[
                    kind
                ]
                return False, f"Not enabled. Set {env}={provider} in .env to offer it."
            if spec.credential and not self._credentials.has(spec.credential):
                return False, f"No credential configured ({spec.credential})."
            if provider == "anthropic":
                from app.providers.llm.anthropic import anthropic_installed

                if not anthropic_installed():
                    return (
                        False,
                        "The Anthropic SDK is not installed (run `uv sync --extra cloud` in apps/api).",
                    )
        if (kind, provider) == ("tts", "piper"):
            from app.providers.tts.piper import piper_installed

            if not piper_installed():
                return False, "Piper is not installed (run `uv sync --extra piper` in apps/api)."
        if (kind, provider) == ("tts", "macos_say"):
            from app.providers.tts.macos_say import MacOsSayProvider

            if not MacOsSayProvider.available():
                return False, "Only available on macOS."
        return True, None

    def options(self, kind: ProviderKind) -> list[ProviderOption]:
        current = self._selections[kind]
        result = []
        for (spec_kind, name), spec in self._specs.items():
            if spec_kind != kind:
                continue
            if spec.locality == "test" and not self.settings.enable_fake_providers:
                continue
            if spec in CLOUD_ADAPTERS and self.settings.ai_mode != "hybrid":
                continue  # local mode: cloud options are not offered at all
            available, reason = self._is_selectable(kind, name)
            result.append(
                ProviderOption(
                    kind=kind,
                    provider=name,
                    display_name=spec.display_name,
                    description=spec.description,
                    locality=spec.locality,
                    available=available,
                    unavailable_reason=reason,
                    requires_consent=spec.locality == "cloud",
                    consented=spec.locality == "cloud" and self._consents.has_consent(kind, name),
                    data_sent=list(spec.data_sent),
                    selected=current.provider == name,
                )
            )
        return result

    async def select(
        self, kind: ProviderKind, selection: Selection, *, confirm_data_transmission: bool
    ) -> None:
        selectable, reason = self._is_selectable(kind, selection.provider)
        if not selectable:
            raise ForbiddenError(reason or "Provider not available.", code="provider_not_selectable")
        spec = self._specs[(kind, selection.provider)]
        if spec.locality == "cloud" and not self._consents.has_consent(kind, selection.provider):
            if not confirm_data_transmission:
                raise ForbiddenError(
                    f"{spec.display_name} sends {', '.join(spec.data_sent) or 'session data'} to a cloud service.",
                    code="consent_required",
                    recovery="Review the data-transmission notice and confirm to continue.",
                )
            self._consents.grant(kind, selection.provider, CONSENT_NOTICE_VERSION)
        self._validate_selection(kind, selection)
        async with self._lock:
            self._selections_store.save(kind, selection)
            self._selections[kind] = selection
            await self._drop_instance(kind)

    def _validate_selection(self, kind: str, selection: Selection) -> None:
        if kind == "stt" and selection.provider == "whisper_cpp" and selection.model:
            if not WHISPER_MODEL_FILE.match(selection.model):
                raise ValidationFailed("Invalid whisper model file name.")
            if not (self.settings.models_dir / "whisper" / selection.model).is_file():
                raise ValidationFailed(
                    f"The model {selection.model} is not downloaded.", code="model_missing"
                )
        if kind == "tts" and selection.provider == "piper" and selection.voice:
            from app.providers.tts.piper import VOICE_ID

            if not VOICE_ID.match(selection.voice):
                raise ValidationFailed("Invalid Piper voice id.")
            if not (self.settings.models_dir / "piper" / f"{selection.voice}.onnx").is_file():
                raise ValidationFailed(
                    f"The voice {selection.voice} is not downloaded.", code="model_missing"
                )
        if (
            kind == "llm"
            and selection.model is not None
            and not re.match(r"^[\w.:/-]{1,200}$", selection.model)
        ):
            raise ValidationFailed("Invalid model name.")

    async def revoke_consent(self, kind: ProviderKind, provider: str) -> None:
        self._consents.revoke(kind, provider)
        if self._selections[kind].provider == provider:
            async with self._lock:
                default = self.default_selection(kind)
                self._selections_store.save(kind, default)
                self._selections[kind] = default
                await self._drop_instance(kind)

    # --- instances -----------------------------------------------------------------------

    def override(self, kind: ProviderKind, instance: Any) -> None:
        """Test hook: force a concrete instance for a component."""
        self._overrides[kind] = instance

    def _build(self, kind: str, selection: Selection) -> Any:
        s = self.settings
        key = (kind, selection.provider)
        if key in self._extra_factories:
            return self._extra_factories[key](selection)
        if key == ("llm", "ollama"):
            from app.providers.llm.ollama import OllamaProvider

            return OllamaProvider(s.ollama_base_url, selection.model or s.ollama_model, s.ollama_keep_alive)
        if key == ("llm", "fake"):
            from app.providers.llm.fake import FakeLanguageModel

            return FakeLanguageModel()
        if key == ("stt", "whisper_cpp"):
            from app.providers.stt.whisper_cpp import WhisperCppProvider

            path = s.models_dir / "whisper" / selection.model if selection.model else s.stt_model_path
            if selection.model and selection.model == s.stt_model_path.name:
                path = s.stt_model_path
            return WhisperCppProvider(s.whisper_cpp_binary, path, s.stt_threads)
        if key == ("stt", "fake"):
            from app.providers.stt.fake import FakeSpeechToText

            return FakeSpeechToText()
        if key == ("tts", "piper"):
            from app.providers.tts.piper import PiperProvider

            voices_dir = s.models_dir / "piper"
            model_path = s.tts_model_path
            if selection.voice and selection.voice != s.tts_model_path.name.removesuffix(".onnx"):
                model_path = voices_dir / f"{selection.voice}.onnx"
            return PiperProvider(model_path, voices_dir)
        if key == ("tts", "macos_say"):
            from app.providers.tts.macos_say import MacOsSayProvider

            return MacOsSayProvider(selection.voice or s.macos_say_voice)
        if key == ("tts", "fake"):
            from app.providers.tts.fake import FakeTextToSpeech

            return FakeTextToSpeech()
        spec = self._specs.get(key)
        if spec is not None and spec.locality == "cloud":
            return self._build_cloud(key, selection)
        raise ValidationFailed(f"No adapter for {kind}/{selection.provider}.")

    def _build_cloud(self, key: tuple[str, str], selection: Selection) -> Any:
        s = self.settings
        spec = self._specs[key]
        secret = self._credentials.get(spec.credential) if spec.credential else None
        if not secret:
            raise ForbiddenError(f"No credential configured ({spec.credential}).", code="credential_missing")
        if key == ("llm", "anthropic"):
            from app.providers.llm.anthropic import AnthropicProvider

            return AnthropicProvider(secret, selection.model or s.anthropic_model)
        if key == ("llm", "openai_compatible"):
            from app.providers.llm.openai_compatible import OpenAICompatibleProvider

            return OpenAICompatibleProvider(s.openai_base_url, secret, selection.model or s.openai_llm_model)
        if key == ("stt", "openai"):
            from app.providers.cloud_speech import OpenAISpeechToText

            return OpenAISpeechToText(s.openai_base_url, secret, selection.model or s.openai_stt_model)
        if key == ("tts", "openai"):
            from app.providers.cloud_speech import OpenAITextToSpeech

            return OpenAITextToSpeech(
                s.openai_base_url, secret, s.openai_tts_model, selection.voice or s.openai_tts_voice
            )
        raise ValidationFailed(f"No adapter for {key[0]}/{key[1]}.")

    def _get(self, kind: str) -> Any:
        if kind in self._overrides:
            return self._overrides[kind]
        selection = self._selections[kind]
        cached = self._instances.get(kind)
        if cached is not None and cached[0] == selection:
            return cached[1]
        instance = self._build(kind, selection)
        if cached is not None:
            self._schedule_close(cached[1])
        self._instances[kind] = (selection, instance)
        return instance

    def llm(self) -> LanguageModelProvider:
        provider: LanguageModelProvider = self._get("llm")
        return provider

    def stt(self) -> SpeechToTextProvider:
        provider: SpeechToTextProvider = self._get("stt")
        return provider

    def tts(self) -> TextToSpeechProvider | None:
        if "tts" not in self._overrides and self._selections["tts"].provider == "none":
            return None
        provider: TextToSpeechProvider = self._get("tts")
        return provider

    async def _drop_instance(self, kind: str) -> None:
        cached = self._instances.pop(kind, None)
        if cached is not None:
            await _close_quietly(cached[1])

    def _schedule_close(self, instance: Any) -> None:
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(_close_quietly(instance))

    async def warm_up(self) -> None:
        """Preload the selected TTS voice so the first reply is not delayed."""
        tts = self.tts()
        warm = getattr(tts, "warm_up", None)
        if warm is not None:
            try:
                await warm()
            except Exception:
                logger.exception("tts_warm_up_failed")

    # --- status ----------------------------------------------------------------------------

    def _spec(self, kind: str, provider: str) -> AdapterSpec:
        return self._specs.get((kind, provider)) or AdapterSpec(kind, provider, provider, "test", "")  # type: ignore[arg-type]

    async def status(self, kind: ProviderKind) -> ProviderStatus:
        selection = self._selections[kind]
        if kind == "tts" and selection.provider == "none" and "tts" not in self._overrides:
            spec = self._spec("tts", "none")
            caps = ProviderCapabilities(
                kind="tts",
                provider="none",
                display_name=spec.display_name,
                locality="local",
                limitations=["Replies are not spoken."],
            )
            return ProviderStatus(
                kind=kind,
                provider="none",
                display_name=spec.display_name,
                locality="local",
                health=ProviderHealth(status="ready", message="Voice replies are turned off."),
                capabilities=caps,
            )
        try:
            instance = self._get(kind)
            caps = instance.capabilities()
            health = await asyncio.wait_for(instance.health_check(), timeout=15)
        except TimeoutError:
            spec = self._spec(kind, selection.provider)
            caps = ProviderCapabilities(
                kind=kind, provider=selection.provider, display_name=spec.display_name, locality=spec.locality
            )
            health = ProviderHealth(
                status="unavailable",
                message="The health check timed out.",
                recovery="Check that the provider is running, then retry.",
            )
        except Exception as exc:
            logger.exception("provider_status_failed", extra={"kind": kind})
            spec = self._spec(kind, selection.provider)
            caps = ProviderCapabilities(
                kind=kind, provider=selection.provider, display_name=spec.display_name, locality=spec.locality
            )
            health = ProviderHealth(
                status="unavailable", message=f"Provider failed to start: {type(exc).__name__}"
            )
        return ProviderStatus(
            kind=kind,
            provider=caps.provider,
            display_name=caps.display_name,
            locality=caps.locality,
            model=caps.model,
            voice=caps.voice,
            health=health,
            capabilities=caps,
        )

    async def statuses(self) -> list[ProviderStatus]:
        return list(await asyncio.gather(self.status("stt"), self.status("llm"), self.status("tts")))

    def privacy(self) -> PrivacySummary:
        flows: list[DataFlow] = []
        rank = {"test": 0, "local": 1, "network": 2, "cloud": 3}
        level: Locality = "test"
        for kind in ("stt", "llm", "tts"):
            if kind in self._overrides:
                caps = self._overrides[kind].capabilities()
                locality, data_sent, provider = caps.locality, caps.data_sent, caps.provider
            else:
                selection = self._selections[kind]
                spec = self._spec(kind, selection.provider)
                locality, data_sent, provider = spec.locality, list(spec.data_sent), spec.name
                if kind == "llm" and selection.provider == "ollama":
                    instance = self._get("llm")
                    caps = instance.capabilities()
                    locality, data_sent = caps.locality, caps.data_sent
            flows.append(DataFlow(kind=kind, provider=provider, locality=locality, data_sent=list(data_sent)))
            if rank[locality] > rank[level]:
                level = locality
        return PrivacySummary(level=level, ai_mode=self.settings.ai_mode, flows=flows)

    def snapshot(self) -> dict[str, Any]:
        """Provider identity recorded on each session for history and review."""
        result: dict[str, Any] = {}
        for kind in ("stt", "llm", "tts"):
            if kind == "tts" and self.tts() is None:
                result[kind] = {"provider": "none", "display_name": "Text only", "locality": "local"}
                continue
            caps = self._get(kind).capabilities()
            result[kind] = {
                "provider": caps.provider,
                "display_name": caps.display_name,
                "model": caps.model,
                "voice": caps.voice,
                "locality": caps.locality,
            }
        return result

    async def aclose(self) -> None:
        for kind in list(self._instances):
            await self._drop_instance(kind)


async def _close_quietly(instance: Any) -> None:
    close = getattr(instance, "aclose", None)
    if close is not None:
        try:
            await close()
        except Exception:
            logger.exception("provider_close_failed")
