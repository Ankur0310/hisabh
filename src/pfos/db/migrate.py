"""Run database migrations to the latest version (called at app start)."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from pfos import config

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{config.DB_PATH}")
    return cfg


def upgrade_to_latest() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(), "head")
