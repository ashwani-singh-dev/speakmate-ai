from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import ContainerDep

router = APIRouter(tags=["health"])
API_VERSION = "0.1.0"


class HealthOut(BaseModel):
    status: Literal["ok"]
    version: str
    uptime_seconds: float
    environment: str


@router.get("/health", response_model=HealthOut, summary="Liveness check (does not contact AI providers)")
async def health(container: ContainerDep) -> HealthOut:
    return HealthOut(
        status="ok",
        version=API_VERSION,
        uptime_seconds=round(time.time() - container.started_at, 1),
        environment=container.settings.app_env,
    )
