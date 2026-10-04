"""ConversationService — session lifecycle across REST and live connections."""

from __future__ import annotations

import asyncio
import logging

from app.conversation.live import LiveSession
from app.conversation.prompts import scenario_snapshot
from app.core.errors import AppError, ConflictError, ValidationFailed
from app.providers.registry import ProviderRegistry
from app.schemas.sessions import CreateSessionRequest, SessionDetail
from app.services.feedback import FeedbackService
from app.services.scenarios import ScenarioService
from app.services.sessions import SessionService

logger = logging.getLogger(__name__)


class LiveHub:
    """Tracks open live connections: at most one per session, bounded overall."""

    def __init__(self, max_connections: int) -> None:
        self.max_connections = max_connections
        self._live: dict[str, LiveSession] = {}

    def get(self, session_id: str) -> LiveSession | None:
        return self._live.get(session_id)

    async def attach(self, session_id: str, live: LiveSession) -> None:
        previous = self._live.get(session_id)
        if previous is not None:
            # A refreshed tab replaces the old connection rather than being refused.
            await previous.close(reason="replaced")
        elif len(self._live) >= self.max_connections:
            raise AppError(
                "Too many live sessions are open.",
                code="too_many_live_sessions",
                status_code=429,
                recovery="Close other practice tabs and try again.",
            )
        self._live[session_id] = live

    def detach(self, session_id: str, live: LiveSession) -> None:
        if self._live.get(session_id) is live:
            del self._live[session_id]

    async def close_all(self) -> None:
        for live in list(self._live.values()):
            await live.close(reason="shutdown")
        self._live.clear()


class ConversationService:
    def __init__(
        self,
        registry: ProviderRegistry,
        sessions: SessionService,
        scenarios: ScenarioService,
        feedback: FeedbackService,
        hub: LiveHub,
    ) -> None:
        self.registry = registry
        self.sessions = sessions
        self.scenarios = scenarios
        self.feedback = feedback
        self.hub = hub

    async def create_session(self, owner_id: str, request: CreateSessionRequest) -> SessionDetail:
        scenario = await asyncio.to_thread(self.scenarios.get_model, request.scenario_id)
        settings = request.settings
        objectives = set(scenario.learning_objectives or [])
        unknown = [o for o in settings.focus_objectives if o not in objectives]
        if unknown:
            raise ValidationFailed(
                "Focus objectives must come from the scenario's learning objectives.",
                details={"unknown": unknown},
            )
        tts = self.registry.tts()
        if settings.voice is not None:
            voices = await tts.list_voices() if tts is not None else []
            if settings.voice not in {v.id for v in voices}:
                raise ValidationFailed(
                    f"The voice '{settings.voice}' is not installed.", code="voice_not_found"
                )
        if tts is None:
            settings = settings.model_copy(update={"voice_enabled": False})
        snapshot = scenario_snapshot(scenario)
        privacy = self.registry.privacy()
        return await asyncio.to_thread(
            self.sessions.create,
            owner_id,
            scenario=scenario,
            snapshot=snapshot,
            settings=settings,
            providers=self.registry.snapshot(),
            privacy_level=privacy.level,
        )

    async def end_session(self, owner_id: str, session_id: str, reason: str = "user_ended") -> None:
        detail = await asyncio.to_thread(self.sessions.get, owner_id, session_id)
        if detail.status == "completed":
            raise ConflictError("This session has already ended.", code="session_already_ended")
        live = self.hub.get(session_id)
        if live is not None:
            await live.end(reason)
        else:
            await self.finalize(session_id, reason)

    async def finalize(self, session_id: str, reason: str) -> None:
        """Mark the session complete and start feedback generation."""
        await asyncio.to_thread(self.sessions.set_status, session_id, "completed", end_reason=reason)
        self.feedback.start(session_id)
        logger.info("session_completed", extra={"session_id": session_id, "reason": reason})

    async def cancel_generation(self, owner_id: str, session_id: str) -> bool:
        await asyncio.to_thread(self.sessions.get, owner_id, session_id)
        live = self.hub.get(session_id)
        if live is None or live.response is None:
            return False
        await live.cancel_generation(reason="api_cancel")
        return True
