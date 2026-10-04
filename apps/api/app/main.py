"""SpeakMate AI API — application factory."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic import TypeAdapter

from app.api.v1.health import API_VERSION
from app.api.v1.router import api_router
from app.container import Container, build_container
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.security import install_security
from app.db.base import utcnow
from app.db.migrations import upgrade_to_head
from app.scenarios.loader import load_definitions, sync_scenarios
from app.schemas import realtime

logger = logging.getLogger(__name__)
RETENTION_INTERVAL_S = 6 * 3600


def apply_retention(container: Container) -> int:
    prefs = container.preferences.get(container.owner_id)
    if prefs.retention_days is None:
        return 0
    cutoff = utcnow() - timedelta(days=prefs.retention_days)
    deleted = container.sessions.delete_older_than(container.owner_id, cutoff)
    if deleted:
        logger.info("retention_deleted_sessions", extra={"count": deleted, "days": prefs.retention_days})
    return deleted


async def _retention_loop(container: Container) -> None:
    while True:
        await asyncio.sleep(RETENTION_INTERVAL_S)
        try:
            await asyncio.to_thread(apply_retention, container)
        except Exception:
            logger.exception("retention_failed")


def create_app(settings: Settings | None = None, *, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_sensitive_content)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.auto_migrate:
            await asyncio.to_thread(upgrade_to_head, settings)
        active = container or build_container(settings)
        app.state.container = active
        definitions = await asyncio.to_thread(load_definitions, settings.scenarios_dir)
        await asyncio.to_thread(sync_scenarios, active.db, definitions)
        # No live connection survives a restart: anything still "active" was interrupted.
        stale = await asyncio.to_thread(
            active.sessions.mark_stale_active_as_interrupted, active.owner_id, utcnow()
        )
        if stale:
            logger.info("sessions_marked_interrupted", extra={"count": stale})
        await asyncio.to_thread(apply_retention, active)
        background = [asyncio.create_task(_retention_loop(active), name="retention")]
        if settings.app_env != "test":
            background.append(asyncio.create_task(active.registry.warm_up(), name="tts-warm-up"))
        logger.info(
            "api_started",
            extra={"host": settings.api_host, "port": settings.api_port, "ai_mode": settings.ai_mode},
        )
        try:
            yield
        finally:
            for task in background:
                task.cancel()
            for task in background:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            await active.aclose()

    is_dev = settings.app_env != "production"
    app = FastAPI(
        title="SpeakMate AI API",
        version=API_VERSION,
        description="Local-first voice conversation coach. All endpoints are versioned under /api/v1.",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs" if is_dev else None,
        redoc_url=None,
    )
    install_error_handlers(app)
    install_security(app, settings)
    app.include_router(api_router, prefix="/api/v1")
    app.openapi = lambda: build_openapi(app)  # type: ignore[method-assign]
    return app


def build_openapi(app: FastAPI) -> dict[str, Any]:
    """OpenAPI plus the live-protocol event schemas (used to generate frontend types)."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    for name, union in (("ClientEvent", realtime.ClientEvent), ("ServerEvent", realtime.ServerEvent)):
        generated = TypeAdapter(union).json_schema(ref_template="#/components/schemas/{model}")
        for def_name, definition in generated.pop("$defs", {}).items():
            components.setdefault(def_name, definition)
        components[name] = generated
    schema["info"]["x-live-protocol-version"] = realtime.PROTOCOL_VERSION
    app.openapi_schema = schema
    return schema
