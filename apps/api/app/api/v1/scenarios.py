from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query

from app.api.deps import ContainerDep
from app.conversation.prompts import DIFFICULTIES, LANGUAGES, STYLES
from app.schemas.scenarios import ConversationOptions, OptionInfo, ScenarioCatalog, ScenarioDetail

router = APIRouter(tags=["scenarios"])

_INTENSITIES = {
    "light": ("Light", "Two key suggestions, kept short."),
    "standard": ("Standard", "A balanced review with up to four suggestions."),
    "detailed": ("Detailed", "Up to six suggestions with alternative wording."),
}


@router.get("/scenarios", response_model=ScenarioCatalog, summary="Search and filter practice scenarios")
async def list_scenarios(
    container: ContainerDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[
        Literal["everyday", "workplace", "interviews", "freelancing", "english", "difficult"] | None, Query()
    ] = None,
    difficulty: Annotated[Literal["beginner", "intermediate", "advanced"] | None, Query()] = None,
) -> ScenarioCatalog:
    return await asyncio.to_thread(
        container.scenarios.catalog, query=q, category=category, difficulty=difficulty
    )


@router.get("/scenarios/{scenario_id}", response_model=ScenarioDetail, summary="Scenario details")
async def get_scenario(
    container: ContainerDep,
    scenario_id: Annotated[str, Path(pattern=r"^[a-z0-9-]{1,80}$")],
) -> ScenarioDetail:
    return await asyncio.to_thread(container.scenarios.get, scenario_id)


@router.get(
    "/conversation-options",
    response_model=ConversationOptions,
    summary="Styles, difficulties and feedback levels for session setup",
)
async def conversation_options() -> ConversationOptions:
    return ConversationOptions(
        styles=[OptionInfo(id=k, label=v["label"], description=v["description"]) for k, v in STYLES.items()],
        difficulties=[
            OptionInfo(id=k, label=v["label"], description=v["description"]) for k, v in DIFFICULTIES.items()
        ],
        feedback_intensities=[
            OptionInfo(id=k, label=label, description=desc) for k, (label, desc) in _INTENSITIES.items()
        ],
        languages=[OptionInfo(id=k, label=v, description=f"Practise in {v}.") for k, v in LANGUAGES.items()],
    )
