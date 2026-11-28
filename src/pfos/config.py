"""App settings. Host is fixed to localhost on purpose (privacy)."""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent

HOST = "127.0.0.1"  # never change: the app must not be reachable from other devices
PORT = int(os.environ.get("PFOS_PORT", "8765"))

# Private data (database, backups, statements) lives OUTSIDE the repo so it can never be committed.
DATA_DIR = Path(os.environ.get("PFOS_DATA_DIR", Path.home() / "pfos-data")).expanduser()
DB_PATH = DATA_DIR / "finance.db"
SECRET_PATH = DATA_DIR / ".session_secret"
BACKUP_DIR = DATA_DIR / "backups"

APP_NAME = "Personal Finance OS"
BRAND = "hisabh"  # the short name in the menu
SESSION_IDLE_MINUTES = 30  # auto-lock after inactivity
PIN_MIN_LENGTH = 4
MAX_PIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 60
