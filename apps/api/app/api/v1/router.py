from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import diagnostics, health, live, progress, providers, scenarios, sessions, settings

api_router = APIRouter()
for module in (health, providers, scenarios, sessions, progress, settings, diagnostics, live):
    api_router.include_router(module.router)
