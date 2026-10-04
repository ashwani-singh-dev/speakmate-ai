from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ScenarioSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    category: str
    summary: str
    difficulty: str
    estimated_minutes: int
    default_style: str
    who_starts: str
    tags: list[str]


class ScenarioDetail(ScenarioSummary):
    version: int
    goal: str
    ai_role: str
    context: str
    opening_line: str | None
    learning_objectives: list[str]
    success_criteria: list[str]
    evaluation_criteria: list[str]
    hints: list[str]


class CategoryInfo(BaseModel):
    id: str
    label: str
    count: int


class ScenarioCatalog(BaseModel):
    categories: list[CategoryInfo]
    items: list[ScenarioSummary]


class OptionInfo(BaseModel):
    id: str
    label: str
    description: str


class ConversationOptions(BaseModel):
    styles: list[OptionInfo]
    difficulties: list[OptionInfo]
    feedback_intensities: list[OptionInfo]
    languages: list[OptionInfo]
