from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import ContainerDep, OwnerDep
from app.core.credentials import KNOWN_CREDENTIALS, CredentialStore
from app.core.errors import AppError, ValidationFailed
from app.models import ConversationSession, ConversationTurn
from app.providers.registry import PrivacySummary
from app.schemas.preferences import Preferences, PreferencesUpdate

router = APIRouter(tags=["settings"])
CredentialPath = Annotated[Literal["ANTHROPIC_API_KEY", "OPENAI_API_KEY"], Path()]


class StoredDataInfo(BaseModel):
    database_path: str | None
    sessions: int
    turns: int


class PrivacyInfo(BaseModel):
    summary: PrivacySummary
    stored: StoredDataInfo
    audio_persisted: bool
    transcripts_persisted: bool
    retention_days: int | None
    logs_include_content: bool
    cloud_providers_enabled: bool
    api_bound_to_loopback: bool


class CredentialStatus(BaseModel):
    name: str
    configured: bool
    source: Literal["environment", "keychain"] | None
    used_by: list[str]
    editable: bool


class CredentialUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=16, max_length=256)


_USED_BY = {
    "ANTHROPIC_API_KEY": ["Anthropic Claude (language model)"],
    "OPENAI_API_KEY": ["OpenAI-compatible LLM", "OpenAI speech-to-text", "OpenAI text-to-speech"],
}


@router.get("/settings/preferences", response_model=Preferences)
async def get_preferences(container: ContainerDep, owner: OwnerDep) -> Preferences:
    return await asyncio.to_thread(container.preferences.get, owner)


@router.patch("/settings/preferences", response_model=Preferences)
async def update_preferences(
    body: PreferencesUpdate, container: ContainerDep, owner: OwnerDep
) -> Preferences:
    return await asyncio.to_thread(container.preferences.update, owner, body)


@router.get("/settings/privacy", response_model=PrivacyInfo, summary="What runs where, and what is stored")
async def privacy(container: ContainerDep, owner: OwnerDep) -> PrivacyInfo:
    def _counts() -> tuple[int, int]:
        with container.db.session() as s:
            sessions = (
                s.scalar(
                    select(func.count())
                    .select_from(ConversationSession)
                    .where(ConversationSession.owner_id == owner)
                )
                or 0
            )
            turns = (
                s.scalar(
                    select(func.count())
                    .select_from(ConversationTurn)
                    .join(ConversationSession, ConversationSession.id == ConversationTurn.session_id)
                    .where(ConversationSession.owner_id == owner)
                )
                or 0
            )
            return int(sessions), int(turns)

    sessions, turns = await asyncio.to_thread(_counts)
    prefs = await asyncio.to_thread(container.preferences.get, owner)
    db_path = container.settings.sqlite_path
    return PrivacyInfo(
        summary=container.registry.privacy(),
        stored=StoredDataInfo(
            database_path=str(db_path) if db_path else None, sessions=sessions, turns=turns
        ),
        audio_persisted=False,
        transcripts_persisted=True,
        retention_days=prefs.retention_days,
        logs_include_content=container.settings.log_sensitive_content,
        cloud_providers_enabled=container.settings.ai_mode == "hybrid",
        api_bound_to_loopback=container.settings.bind_is_loopback,
    )


@router.get(
    "/settings/credentials",
    response_model=list[CredentialStatus],
    summary="Which cloud credentials are configured (values are never returned)",
)
async def credentials(container: ContainerDep) -> list[CredentialStatus]:
    store = container.credentials
    result = []
    for name in KNOWN_CREDENTIALS:
        source = (
            store.source(name)
            if isinstance(store, CredentialStore)
            else ("environment" if store.has(name) else None)
        )
        result.append(
            CredentialStatus(
                name=name,
                configured=source is not None,
                source=source,
                used_by=_USED_BY.get(name, []),
                editable=isinstance(store, CredentialStore) and source != "environment",
            )
        )
    return result


@router.put(
    "/settings/credentials/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Store a credential in the macOS Keychain",
)
async def set_credential(name: CredentialPath, body: CredentialUpdate, container: ContainerDep) -> None:
    store = container.credentials
    if not isinstance(store, CredentialStore):
        raise AppError("Credentials cannot be changed in this environment.", code="credentials_read_only")
    try:
        await asyncio.to_thread(store.set, name, body.value)
    except ValueError as exc:
        raise ValidationFailed(str(exc), code="invalid_credential") from exc
    except RuntimeError as exc:
        raise AppError(str(exc), code="keychain_unavailable", status_code=503) from exc
    container.registry.reload_selections()


@router.delete(
    "/settings/credentials/{name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a credential from the macOS Keychain",
)
async def delete_credential(name: CredentialPath, container: ContainerDep) -> None:
    store = container.credentials
    if isinstance(store, CredentialStore):
        await asyncio.to_thread(store.delete, name)
    container.registry.reload_selections()
