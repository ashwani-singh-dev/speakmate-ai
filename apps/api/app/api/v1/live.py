"""WebSocket endpoint for the live conversation studio. Protocol: app/schemas/realtime.py."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.container import Container
from app.conversation.live import LiveDeps, LiveSession
from app.core.errors import AppError, NotFoundError
from app.core.security import origin_allowed
from app.models import ConversationSession

router = APIRouter(tags=["live"])
logger = logging.getLogger(__name__)
MAX_BINARY_FRAME = 64 * 1024  # 2 s of 16 kHz mono PCM; clients send ~100 ms frames

CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404
CLOSE_GONE = 4410
CLOSE_TOO_MANY = 4429


@router.websocket("/sessions/{session_id}/live")
async def live_session(websocket: WebSocket, session_id: str) -> None:
    container: Container = websocket.app.state.container
    settings = container.settings
    if not origin_allowed(websocket.headers.get("origin"), settings):
        await websocket.close(code=CLOSE_FORBIDDEN, reason="origin not allowed")
        return
    owner = container.owner_id
    try:
        detail = await asyncio.to_thread(container.sessions.get, owner, session_id)
    except NotFoundError:
        await websocket.close(code=CLOSE_NOT_FOUND, reason="session not found")
        return
    if detail.status == "completed":
        await websocket.close(code=CLOSE_GONE, reason="session already ended")
        return

    def _snapshot() -> dict[str, object]:
        with container.db.session() as s:
            row = s.get(ConversationSession, session_id)
            return dict(row.scenario_snapshot) if row else {}

    scenario_snapshot = await asyncio.to_thread(_snapshot)
    prefs = await asyncio.to_thread(container.preferences.get, owner)
    await websocket.accept()

    async def send_json(payload: dict[str, object]) -> None:
        await websocket.send_json(payload)

    live = LiveSession(
        detail,
        scenario_snapshot,
        LiveDeps(
            settings=settings,
            registry=container.registry,
            sessions=container.sessions,
            finalize_session=container.conversation.finalize,
            user_name=prefs.display_name,
        ),
        send_json,
    )
    try:
        await container.hub.attach(session_id, live)
    except AppError:
        await websocket.close(code=CLOSE_TOO_MANY, reason="too many live sessions")
        return
    if detail.status in ("interrupted", "paused"):
        await asyncio.to_thread(container.sessions.set_status, session_id, "active")
    await live.start()
    try:
        while not live.closed:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if (text := message.get("text")) is not None:
                await live.handle_text(text)
            elif (data := message.get("bytes")) is not None:
                if len(data) > MAX_BINARY_FRAME:
                    await live.reject_frame("Audio frame too large; it was dropped.")
                    continue
                await live.handle_binary(data)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("live_connection_failed", extra={"session_id": session_id})
    finally:
        container.hub.detach(session_id, live)
        if not live.sm.terminal:
            await live.close(reason="disconnected")
        with contextlib.suppress(Exception):
            await websocket.close()
