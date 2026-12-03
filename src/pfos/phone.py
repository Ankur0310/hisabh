"""Start the hisabh engine inside the Android app (Chaquopy calls start() from a background thread).

The phone runs the same app as the laptop, on 127.0.0.1 inside the app only, with its data in the app's own
private folder. It has no local AI and can't unlock protected files; it syncs with the laptop over Wi-Fi.
"""

from __future__ import annotations

import os
from pathlib import Path


def start(port: int = 8765) -> None:
    home = Path(os.environ.get("HOME") or ".")  # the app's private files folder on Android
    os.environ.setdefault("PFOS_DATA_DIR", str(home / "hisabh-data"))
    os.environ["PFOS_DEVICE"] = "phone"
    os.environ["PFOS_PORT"] = str(port)

    import uvicorn  # after the environment is set: pfos.config reads it when first imported

    from pfos.main import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")
