from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Response, status

from app.api.deps import ContainerDep, OwnerDep
from app.core.errors import ValidationFailed
from app.schemas.feedback import FeedbackReportOut, RateFeedbackRequest
from app.schemas.sessions import (
    CreateSessionRequest,
    DeleteResult,
    EndSessionRequest,
    SessionDetail,
    SessionPage,
    TurnOut,
)

router = APIRouter(tags=["sessions"])
SessionId = Annotated[str, Path(pattern=r"^[0-9a-f-]{36}$")]


@router.post(
    "/sessions",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a practice session from a scenario",
)
async def create_session(
    body: CreateSessionRequest, container: ContainerDep, owner: OwnerDep
) -> SessionDetail:
    return await container.conversation.create_session(owner, body)


@router.get("/history", response_model=SessionPage, summary="Search and filter past sessions")
async def history(
    container: ContainerDep,
    owner: OwnerDep,
    q: Annotated[str | None, Query(max_length=100, description="Search titles and transcripts")] = None,
    scenario_id: Annotated[str | None, Query(pattern=r"^[a-z0-9-]{1,80}$")] = None,
    category: Annotated[str | None, Query(pattern=r"^[a-z]{1,20}$")] = None,
    status_filter: Annotated[
        Literal["active", "paused", "completed", "interrupted", "failed"] | None, Query(alias="status")
    ] = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> SessionPage:
    return await asyncio.to_thread(
        container.sessions.list_sessions,
        owner,
        query=q,
        scenario_id=scenario_id,
        category=category,
        status=status_filter,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get("/sessions/export", summary="Export sessions (transcripts, metrics, feedback) as JSON")
async def export_sessions(
    container: ContainerDep,
    owner: OwnerDep,
    ids: Annotated[list[str] | None, Query(max_length=500)] = None,
) -> Response:
    data = await asyncio.to_thread(container.sessions.export, owner, ids)
    return Response(
        content=json.dumps(data, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="speakmate-export.json"'},
    )


@router.get("/sessions/{session_id}", response_model=SessionDetail, summary="Session with its transcript")
async def get_session(session_id: SessionId, container: ContainerDep, owner: OwnerDep) -> SessionDetail:
    return await asyncio.to_thread(container.sessions.get, owner, session_id)


@router.get("/sessions/{session_id}/turns", response_model=list[TurnOut], summary="Transcript turns")
async def get_turns(session_id: SessionId, container: ContainerDep, owner: OwnerDep) -> list[TurnOut]:
    detail = await asyncio.to_thread(container.sessions.get, owner, session_id)
    return detail.turns


@router.post(
    "/sessions/{session_id}/end",
    status_code=status.HTTP_202_ACCEPTED,
    summary="End a session and start feedback generation",
)
async def end_session(
    session_id: SessionId, container: ContainerDep, owner: OwnerDep, body: EndSessionRequest | None = None
) -> dict[str, str]:
    await container.conversation.end_session(owner, session_id, (body or EndSessionRequest()).reason)
    return {"status": "completed"}


@router.post("/sessions/{session_id}/cancel", summary="Cancel the reply currently being generated")
async def cancel_generation(
    session_id: SessionId, container: ContainerDep, owner: OwnerDep
) -> dict[str, bool]:
    return {"cancelled": await container.conversation.cancel_generation(owner, session_id)}


@router.delete("/sessions/{session_id}", response_model=DeleteResult, summary="Delete one session")
async def delete_session(session_id: SessionId, container: ContainerDep, owner: OwnerDep) -> DeleteResult:
    live = container.hub.get(session_id)
    if live is not None:
        await live.close(reason="deleted")
    return DeleteResult(deleted=await asyncio.to_thread(container.sessions.delete, owner, session_id))


@router.delete("/sessions", response_model=DeleteResult, summary="Delete all local history")
async def delete_all_sessions(
    container: ContainerDep,
    owner: OwnerDep,
    confirm: Annotated[str, Query(description="Must be 'delete-all'")],
) -> DeleteResult:
    if confirm != "delete-all":
        raise ValidationFailed(
            "Confirmation is required to delete all history.", code="confirmation_required"
        )
    await container.hub.close_all()
    return DeleteResult(deleted=await asyncio.to_thread(container.sessions.delete_all, owner))


@router.get("/sessions/{session_id}/feedback", response_model=FeedbackReportOut, summary="Session review")
async def get_feedback(session_id: SessionId, container: ContainerDep, owner: OwnerDep) -> FeedbackReportOut:
    return await asyncio.to_thread(container.feedback.get_report, owner, session_id)


@router.post(
    "/sessions/{session_id}/feedback/regenerate",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry AI coaching for a session",
)
async def regenerate_feedback(
    session_id: SessionId, container: ContainerDep, owner: OwnerDep
) -> dict[str, str]:
    await container.feedback.regenerate_ai(owner, session_id)
    return {"status": "generating"}


@router.put(
    "/sessions/{session_id}/feedback/items/{item_id}/rating",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a feedback item as useful or not useful",
)
async def rate_feedback(
    session_id: SessionId,
    item_id: Annotated[str, Path(pattern=r"^[0-9a-f-]{36}$")],
    body: RateFeedbackRequest,
    container: ContainerDep,
    owner: OwnerDep,
) -> Response:
    await asyncio.to_thread(container.feedback.rate_item, owner, session_id, item_id, body.rating)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
