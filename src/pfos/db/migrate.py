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


def _current_and_head() -> tuple[str | None, str | None]:
    import sqlite3

    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    try:
        con = sqlite3.connect(config.DB_PATH)
        row = con.execute("SELECT version_num FROM alembic_version").fetchone()
        con.close()
    except sqlite3.Error:
        return None, head
    return (row[0] if row else None), head


def upgrade_to_latest() -> None:
    """Bring the database to the latest version. An existing database is backed up first, and the
    upgrade stops if that backup cannot be made."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.DB_PATH.exists():
        current, head = _current_and_head()
        if current is not None and current != head:
            from pfos.services import backup

            copy = backup.make_backup(f"before-upgrade-{current}-to-{head}")
            if not copy.exists() or copy.stat().st_size == 0:
                raise RuntimeError(f"Could not back up the database before upgrading it ({copy})")
    command.upgrade(alembic_config(), "head")
