from __future__ import annotations

import asyncio
import json
from pathlib import Path as FsPath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import ContainerDep
from app.core.errors import ProviderUnavailable
from app.providers.base import ProviderError, ProviderKind, VoiceInfo
from app.providers.registry import PrivacySummary, ProviderOption, ProviderStatus, Selection

router = APIRouter(tags=["providers"])
CATALOG_PATH = FsPath(__file__).resolve().parents[2] / "model_catalog.json"
KindPath = Annotated[Literal["llm", "stt", "tts"], Path()]


class SelectionOut(BaseModel):
    provider: str
    model: str | None = None
    voice: str | None = None


class ComponentOut(BaseModel):
    kind: ProviderKind
    selection: SelectionOut
    status: ProviderStatus
    options: list[ProviderOption]


class ProvidersOut(BaseModel):
    ai_mode: str
    privacy: PrivacySummary
    components: list[ComponentOut]


class SelectProviderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(pattern=r"^[a-z_]{2,40}$")
    model: str | None = Field(default=None, max_length=200)
    voice: str | None = Field(default=None, max_length=120)
    confirm_data_transmission: bool = False


class CatalogModel(BaseModel):
    id: str
    kind: str
    engine: str
    title: str
    description: str
    languages: list[str]
    recommended: bool
    license: str
    license_url: str
    size_bytes: int
    installed: bool
    file_name: str
    download_command: str


class LlmModelOut(BaseModel):
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    family: str | None = None
    selected: bool = False


class LlmModelsOut(BaseModel):
    provider: str
    models: list[LlmModelOut]
    error: str | None = None
    recovery: str | None = None


async def _component(container: Any, kind: ProviderKind) -> ComponentOut:
    selection = container.registry.selection(kind)
    return ComponentOut(
        kind=kind,
        selection=SelectionOut(provider=selection.provider, model=selection.model, voice=selection.voice),
        status=await container.registry.status(kind),
        options=container.registry.options(kind),
    )


@router.get("/providers", response_model=ProvidersOut, summary="Selected providers, readiness and choices")
async def get_providers(container: ContainerDep) -> ProvidersOut:
    components = await asyncio.gather(*(_component(container, k) for k in ("stt", "llm", "tts")))
    return ProvidersOut(
        ai_mode=container.settings.ai_mode, privacy=container.registry.privacy(), components=list(components)
    )


@router.get("/providers/health", response_model=list[ProviderStatus], summary="Run provider health checks")
async def providers_health(container: ContainerDep) -> list[ProviderStatus]:
    return await container.registry.statuses()


@router.put("/providers/{kind}", response_model=ComponentOut, summary="Choose the provider for a component")
async def select_provider(
    kind: KindPath, body: SelectProviderRequest, container: ContainerDep
) -> ComponentOut:
    await container.registry.select(
        kind,
        Selection(provider=body.provider, model=body.model, voice=body.voice),
        confirm_data_transmission=body.confirm_data_transmission,
    )
    if kind == "tts":
        asyncio.get_running_loop().create_task(container.registry.warm_up())
    return await _component(container, kind)


@router.delete(
    "/providers/{kind}/consent/{provider}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Withdraw consent for a cloud provider (switches back to the local default)",
)
async def revoke_consent(
    kind: KindPath, provider: Annotated[str, Path(pattern=r"^[a-z_]{2,40}$")], container: ContainerDep
) -> None:
    await container.registry.revoke_consent(kind, provider)


@router.get(
    "/providers/llm/models", response_model=LlmModelsOut, summary="Language models installed in Ollama"
)
async def llm_models(container: ContainerDep) -> LlmModelsOut:
    llm = container.registry.llm()
    lister = getattr(llm, "list_models", None)
    selected = container.registry.selection("llm").model
    if lister is None:
        return LlmModelsOut(provider=llm.name, models=[])
    try:
        models = await lister()
    except ProviderError as exc:
        return LlmModelsOut(provider=llm.name, models=[], error=exc.message, recovery=exc.recovery)
    return LlmModelsOut(
        provider=llm.name,
        models=[LlmModelOut(**m, selected=m["name"] == selected) for m in models if m.get("name")],
    )


@router.get(
    "/providers/tts/voices", response_model=list[VoiceInfo], summary="Voices for the selected TTS provider"
)
async def tts_voices(container: ContainerDep) -> list[VoiceInfo]:
    tts = container.registry.tts()
    if tts is None:
        return []
    try:
        return await tts.list_voices()
    except ProviderError as exc:
        raise ProviderUnavailable(exc.message, recovery=exc.recovery) from exc


@router.get(
    "/providers/catalog",
    response_model=list[CatalogModel],
    summary="Downloadable speech models, with size, licence and install status",
)
async def model_catalog(container: ContainerDep) -> list[CatalogModel]:
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    models_dir = container.settings.models_dir
    result = []
    for m in data["models"]:
        files = m["files"]
        primary = files[0]["path"]
        installed = all((models_dir / f["path"]).is_file() for f in files)
        result.append(
            CatalogModel(
                id=m["id"],
                kind=m["kind"],
                engine=m["engine"],
                title=m["title"],
                description=m["description"],
                languages=m["languages"],
                recommended=m["recommended"],
                license=m["license"],
                license_url=m["license_url"],
                size_bytes=sum(f["size_bytes"] for f in files),
                installed=installed,
                file_name=FsPath(primary).name,
                download_command=f"python3 scripts/models.py download {m['id']}",
            )
        )
    return result
