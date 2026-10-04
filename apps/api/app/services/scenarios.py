from __future__ import annotations

from sqlalchemy import func, or_, select

from app.core.errors import NotFoundError
from app.db.session import Database
from app.models import Scenario
from app.scenarios.loader import CATEGORIES
from app.schemas.scenarios import CategoryInfo, ScenarioCatalog, ScenarioDetail, ScenarioSummary


class ScenarioService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def catalog(
        self, *, query: str | None = None, category: str | None = None, difficulty: str | None = None
    ) -> ScenarioCatalog:
        with self.db.session() as s:
            stmt = select(Scenario).where(Scenario.is_active.is_(True))
            if category:
                stmt = stmt.where(Scenario.category == category)
            if difficulty:
                stmt = stmt.where(Scenario.difficulty == difficulty)
            if query:
                like = f"%{query.strip()[:100]}%"
                stmt = stmt.where(
                    or_(Scenario.title.ilike(like), Scenario.summary.ilike(like), Scenario.goal.ilike(like))
                )
            rows = s.scalars(stmt.order_by(Scenario.category, Scenario.difficulty, Scenario.title)).all()
            counts = dict(
                s.execute(
                    select(Scenario.category, func.count())
                    .where(Scenario.is_active.is_(True))
                    .group_by(Scenario.category)
                ).all()
            )
            categories = [
                CategoryInfo(id=key, label=label, count=int(counts.get(key, 0)))
                for key, label in CATEGORIES.items()
            ]
            return ScenarioCatalog(
                categories=categories, items=[ScenarioSummary.model_validate(r) for r in rows]
            )

    def get_model(self, scenario_id: str) -> Scenario:
        with self.db.session() as s:
            row = s.get(Scenario, scenario_id)
            if row is None or not row.is_active:
                raise NotFoundError("That scenario does not exist.", code="scenario_not_found")
            s.expunge(row)
            return row

    def get(self, scenario_id: str) -> ScenarioDetail:
        return ScenarioDetail.model_validate(self.get_model(scenario_id))
