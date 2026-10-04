from __future__ import annotations

from pathlib import Path

import pytest

from app.core.credentials import StaticCredentials
from app.core.errors import ForbiddenError, ValidationFailed
from app.providers.registry import AdapterSpec, ProviderRegistry, Selection
from tests.conftest import make_settings


class MemorySelections:
    def __init__(self) -> None:
        self.data: dict[str, Selection] = {}

    def load(self) -> dict[str, Selection]:
        return dict(self.data)

    def save(self, kind: str, selection: Selection) -> None:
        self.data[kind] = selection


class MemoryConsents:
    def __init__(self) -> None:
        self.granted: set[tuple[str, str]] = set()

    def has_consent(self, kind: str, provider: str) -> bool:
        return (kind, provider) in self.granted

    def grant(self, kind: str, provider: str, notice_version: str) -> None:
        self.granted.add((kind, provider))

    def revoke(self, kind: str, provider: str) -> None:
        self.granted.discard((kind, provider))


CLOUD = AdapterSpec(
    "llm", "cloudy", "Cloudy", "cloud", "A cloud LLM", data_sent=("transcripts",), credential="CLOUDY_KEY"
)


def registry(
    tmp_path: Path, *, mode: str = "local", creds: dict[str, str] | None = None, **overrides: object
) -> ProviderRegistry:
    settings = make_settings(tmp_path, ai_mode=mode, **overrides)
    from app.providers.llm.fake import FakeLanguageModel

    return ProviderRegistry(
        settings,
        MemorySelections(),
        MemoryConsents(),
        StaticCredentials(creds),
        extra_adapters=(CLOUD,),
        factories={("llm", "cloudy"): lambda _s: FakeLanguageModel()},
    )


def test_defaults_come_from_settings(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    assert reg.selection("llm") == Selection("fake")
    assert reg.privacy().level == "test"


def test_fake_providers_hidden_without_flag(tmp_path: Path) -> None:
    reg = registry(
        tmp_path,
        enable_fake_providers=False,
        llm_provider="ollama",
        stt_provider="whisper_cpp",
        tts_provider="macos_say",
    )
    assert all(o.provider != "fake" for o in reg.options("llm"))
    assert reg.privacy().level == "local"


async def test_cloud_disabled_in_local_mode(tmp_path: Path) -> None:
    reg = registry(tmp_path, creds={"CLOUDY_KEY": "x" * 20})
    option = next(o for o in reg.options("llm") if o.provider == "cloudy")
    assert not option.available
    assert "AI_MODE=local" in (option.unavailable_reason or "")
    with pytest.raises(ForbiddenError):
        await reg.select("llm", Selection("cloudy"), confirm_data_transmission=True)


async def test_cloud_requires_credential_and_consent(tmp_path: Path) -> None:
    no_key = registry(tmp_path, mode="hybrid")
    with pytest.raises(ForbiddenError, match="credential"):
        await no_key.select("llm", Selection("cloudy"), confirm_data_transmission=True)

    reg = registry(tmp_path, mode="hybrid", creds={"CLOUDY_KEY": "x" * 20})
    with pytest.raises(ForbiddenError) as exc:
        await reg.select("llm", Selection("cloudy"), confirm_data_transmission=False)
    assert exc.value.code == "consent_required"
    assert reg.selection("llm").provider == "fake"  # nothing changed

    await reg.select("llm", Selection("cloudy"), confirm_data_transmission=True)
    assert reg.selection("llm").provider == "cloudy"
    assert reg.privacy().level == "cloud"

    await reg.revoke_consent("llm", "cloudy")
    assert reg.selection("llm").provider == "fake"


async def test_selection_swaps_and_closes_instance(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    first = reg.tts()
    await reg.select("tts", Selection("none"), confirm_data_transmission=False)
    assert reg.tts() is None
    await reg.select("tts", Selection("fake"), confirm_data_transmission=False)
    assert reg.tts() is not first


async def test_invalid_model_names_rejected(tmp_path: Path) -> None:
    reg = registry(tmp_path, enable_fake_providers=True)
    with pytest.raises(ValidationFailed):
        await reg.select(
            "stt", Selection("whisper_cpp", model="../../secret.bin"), confirm_data_transmission=False
        )
    with pytest.raises(ValidationFailed, match="not downloaded"):
        await reg.select(
            "stt", Selection("whisper_cpp", model="ggml-small.en.bin"), confirm_data_transmission=False
        )


def test_unselectable_stored_choice_falls_back_to_configured_default(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    selections = MemorySelections()
    selections.data["llm"] = Selection("cloudy")  # stored earlier, but now not allowed
    reg = ProviderRegistry(
        settings, selections, MemoryConsents(), StaticCredentials(), extra_adapters=(CLOUD,)
    )
    assert reg.selection("llm") == Selection("fake")


async def test_status_reports_unhealthy_provider_without_raising(tmp_path: Path) -> None:
    from app.providers.base import ProviderHealth

    class Broken:
        name = "broken"

        def capabilities(self):  # type: ignore[no-untyped-def]
            from app.providers.base import ProviderCapabilities

            return ProviderCapabilities(
                kind="llm", provider="broken", display_name="Broken", locality="local"
            )

        async def health_check(self) -> ProviderHealth:
            raise RuntimeError("boom")

    reg = registry(tmp_path)
    reg.override("llm", Broken())
    status = await reg.status("llm")
    assert status.health.status == "unavailable"
