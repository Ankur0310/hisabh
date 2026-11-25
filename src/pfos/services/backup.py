"""Backups of the database (BR-E3). Uses SQLite's online backup, safe while the app runs."""

import sqlite3
from datetime import datetime
from pathlib import Path

from pfos import config


def backup_dir() -> Path:
    d = config.DATA_DIR / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def make_backup(label: str = "manual") -> Path:
    dst = backup_dir() / f"finance-{datetime.now():%Y%m%d-%H%M%S}-{label}.db"
    src = sqlite3.connect(config.DB_PATH)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    out.close()
    src.close()
    return dst


def list_backups() -> list:
    return sorted(backup_dir().glob("finance-*.db"), reverse=True)


def restore(name: str) -> Path:
    """Copy a backup over the live database (a safety backup of the current state is made first)."""
    path = backup_dir() / Path(name).name
    if not path.exists() or not path.name.startswith("finance-"):
        raise FileNotFoundError(name)
    safety = make_backup("before-restore")
    from pfos.db.session import reset_engine

    reset_engine()
    src = sqlite3.connect(path)
    dst = sqlite3.connect(config.DB_PATH)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return safety
