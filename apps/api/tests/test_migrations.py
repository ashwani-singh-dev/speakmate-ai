from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

import app.models  # noqa: F401
from app.db.base import Base
from app.db.migrations import alembic_config, upgrade_to_head
from app.scenarios.loader import CATEGORIES, load_definitions, sync_scenarios
from tests.conftest import make_settings


def test_upgrade_matches_models_and_downgrades(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    upgrade_to_head(settings)
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == [], f"models and migrations differ: {diff}"
    tables = set(inspect(engine).get_table_names())
    assert {"conversation_sessions", "conversation_turns", "feedback_evidence", "provider_consents"} <= tables
    command.downgrade(alembic_config(settings), "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()


def test_scenarios_are_valid_and_sync_idempotently(tmp_path: Path) -> None:
    from app.db.session import Database

    settings = make_settings(tmp_path)
    upgrade_to_head(settings)
    definitions = load_definitions(settings.scenarios_dir)
    assert len(definitions) >= 12
    assert {d.category for d in definitions} == set(CATEGORIES)
    for d in definitions:
        if d.who_starts == "ai":
            assert d.opening_line, d.id
    db = Database(settings)
    assert sync_scenarios(db, definitions)["created"] == len(definitions)
    assert sync_scenarios(db, definitions) == {"created": 0, "updated": 0, "deactivated": 0}
    assert sync_scenarios(db, definitions[1:])["deactivated"] == 1
    assert sync_scenarios(db, definitions)["updated"] == 1  # re-activated
    db.dispose()
