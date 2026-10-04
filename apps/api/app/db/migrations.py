from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import API_ROOT, Settings


def alembic_config(settings: Settings) -> Config:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    config.attributes["configure_logging"] = False
    return config


def upgrade_to_head(settings: Settings) -> None:
    path = settings.sqlite_path
    if path is not None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(settings), "head")
