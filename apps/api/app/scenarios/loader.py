"""Scenario definitions: YAML files validated and synced into the database."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select

from app.db.base import utcnow
from app.db.session import Database
from app.models import Scenario

logger = logging.getLogger(__name__)

CATEGORIES: dict[str, str] = {
    "everyday": "Everyday life",
    "workplace": "Workplace",
    "interviews": "Interviews",
    "freelancing": "Freelancing",
    "english": "English practice",
    "difficult": "Difficult conversations",
}

Category = Literal["everyday", "workplace", "interviews", "freelancing", "english", "difficult"]
Difficulty = Literal["beginner", "intermediate", "advanced"]
StyleName = Literal[
    "friendly", "neutral_professional", "busy_client", "curious_interviewer", "skeptical_stakeholder"
]


class ScenarioDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=80)
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=120)
    category: Category
    summary: str = Field(min_length=10, max_length=300)
    difficulty: Difficulty
    estimated_minutes: int = Field(ge=1, le=60)
    goal: str = Field(min_length=10, max_length=600)
    ai_role: str = Field(min_length=10, max_length=600)
    context: str = Field(min_length=10, max_length=1500)
    default_style: StyleName
    who_starts: Literal["user", "ai"]
    opening_line: str | None = Field(default=None, max_length=400)
    learning_objectives: list[str] = Field(min_length=1, max_length=8)
    success_criteria: list[str] = Field(default_factory=list, max_length=8)
    evaluation_criteria: list[str] = Field(default_factory=list, max_length=8)
    hints: list[str] = Field(default_factory=list, max_length=10)
    constraints: list[str] = Field(default_factory=list, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _opening(self) -> ScenarioDefinition:
        if self.who_starts == "user" and self.opening_line:
            raise ValueError("opening_line is only used when who_starts is 'ai'")
        return self

    def content_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()


class ScenarioLoadError(Exception):
    pass


def load_definitions(directory: Path) -> list[ScenarioDefinition]:
    if not directory.is_dir():
        raise ScenarioLoadError(f"Scenario directory not found: {directory}")
    definitions: list[ScenarioDefinition] = []
    errors: list[str] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            definition = ScenarioDefinition.model_validate(raw)
        except (yaml.YAMLError, ValidationError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        if definition.id in seen:
            errors.append(f"{path.name}: duplicate scenario id {definition.id}")
            continue
        seen.add(definition.id)
        definitions.append(definition)
    if errors:
        raise ScenarioLoadError("Invalid scenario files:\n" + "\n".join(errors))
    return definitions


def sync_scenarios(db: Database, definitions: list[ScenarioDefinition]) -> dict[str, int]:
    """Upsert built-in scenarios; deactivate built-ins whose file was removed."""
    created = updated = deactivated = 0
    with db.session() as s:
        existing = {row.id: row for row in s.scalars(select(Scenario)).all()}
        for definition in definitions:
            data = definition.model_dump()
            digest = definition.content_hash()
            row = existing.get(definition.id)
            if row is None:
                s.add(Scenario(**data, content_hash=digest, is_builtin=True, is_active=True))
                created += 1
            elif row.content_hash != digest or not row.is_active:
                for key, value in data.items():
                    setattr(row, key, value)
                row.content_hash = digest
                row.is_active = True
                row.updated_at = utcnow()
                updated += 1
        ids = {d.id for d in definitions}
        for row in existing.values():
            if row.is_builtin and row.id not in ids and row.is_active:
                row.is_active = False
                deactivated += 1
    logger.info(
        "scenarios_synced",
        extra={
            "scenarios_created": created,
            "scenarios_updated": updated,
            "scenarios_deactivated": deactivated,
        },
    )
    return {"created": created, "updated": updated, "deactivated": deactivated}
