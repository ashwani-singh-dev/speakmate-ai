"""Composition root: builds and owns every long-lived service."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.conversation.service import ConversationService, LiveHub
from app.core.config import Settings
from app.core.credentials import CredentialStore
from app.db.session import Database
from app.providers.registry import CredentialLookup, ProviderRegistry
from app.services.feedback import FeedbackService
from app.services.preferences import DbConsentStore, DbSelectionStore, PreferenceService
from app.services.scenarios import ScenarioService
from app.services.sessions import SessionService


@dataclass
class Container:
    settings: Settings
    db: Database
    registry: ProviderRegistry
    sessions: SessionService
    scenarios: ScenarioService
    feedback: FeedbackService
    preferences: PreferenceService
    conversation: ConversationService
    hub: LiveHub
    credentials: CredentialLookup
    started_at: float = field(default_factory=time.time)

    @property
    def owner_id(self) -> str:
        return self.settings.owner_id

    async def aclose(self) -> None:
        await self.hub.close_all()
        await self.feedback.aclose()
        await self.registry.aclose()
        self.db.dispose()


def build_container(settings: Settings, *, credentials: CredentialLookup | None = None) -> Container:
    db = Database(settings)
    creds = credentials or CredentialStore(use_keychain=settings.app_env != "test")
    registry = ProviderRegistry(
        settings,
        selections=DbSelectionStore(db, settings.owner_id),
        consents=DbConsentStore(db, settings.owner_id),
        credentials=creds,
    )
    sessions = SessionService(db)
    scenarios = ScenarioService(db)
    feedback = FeedbackService(db, registry, max_tokens=settings.llm_feedback_max_tokens)
    hub = LiveHub(settings.max_live_connections)
    conversation = ConversationService(registry, sessions, scenarios, feedback, hub)
    return Container(
        settings=settings,
        db=db,
        registry=registry,
        sessions=sessions,
        scenarios=scenarios,
        feedback=feedback,
        preferences=PreferenceService(db),
        conversation=conversation,
        hub=hub,
        credentials=creds,
    )
