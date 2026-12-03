"""App settings. Host is fixed to localhost on purpose (privacy)."""

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent

HOST = "127.0.0.1"  # never change: the app must not be reachable from other devices
PORT = int(os.environ.get("PFOS_PORT", "8765"))

# Private data (database, backups, statements) lives OUTSIDE the repo so it can never be committed.
# New installs use ~/hisabh-data; an install from before the rename keeps ~/pfos-data.
_LEGACY_DATA = Path.home() / "pfos-data"
_DEFAULT_DATA = _LEGACY_DATA if _LEGACY_DATA.exists() else Path.home() / "hisabh-data"
DATA_DIR = Path(os.environ.get("PFOS_DATA_DIR", _DEFAULT_DATA)).expanduser()
DB_PATH = DATA_DIR / "finance.db"
SECRET_PATH = DATA_DIR / ".session_secret"
BACKUP_DIR = DATA_DIR / "backups"

APP_NAME = "hisabh"
DEVICE = os.environ.get("PFOS_DEVICE", "laptop")  # "phone" inside the Android app: no local AI, syncs with a laptop
BRAND = "hisabh"  # the short name in the menu
REPO = "Ankur0310/hisabh"  # where feedback goes (as a GitHub issue the person opens themselves)
FEEDBACK_EMAIL = os.environ.get("HISABH_FEEDBACK_EMAIL", "")  # optional second way to send feedback
SESSION_IDLE_MINUTES = 30  # auto-lock after inactivity
PIN_MIN_LENGTH = 4
MAX_PIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 60
