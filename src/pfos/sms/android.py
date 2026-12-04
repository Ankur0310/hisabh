"""The phone's SMS, through the Android app (SmsReader.java). Off the phone none of this is available."""

from __future__ import annotations

import json
import time
from typing import Any

from pfos import config

FIRST_READ_DAYS = 45  # the first time: about one statement's worth of SMS
LIMIT = 3000


def _reader() -> Any:
    if config.DEVICE != "phone":
        return None
    try:
        from java import jclass  # only inside the Android app (Chaquopy)

        return jclass("in.hisabh.phone.SmsReader")
    except Exception:  # an older app without SmsReader, or not Android at all
        return None


def available() -> bool:
    return _reader() is not None


def has_permission() -> bool:
    r = _reader()
    return bool(r and r.hasPermission())


def ask() -> None:
    r = _reader()
    if r:
        r.ask()


def open_settings() -> None:
    r = _reader()
    if r:
        r.openSettings()


def since(last_read_ms: int) -> int:
    return last_read_ms or int((time.time() - FIRST_READ_DAYS * 86400) * 1000)


def read(since_ms: int) -> list[dict[str, Any]]:
    r = _reader()
    if not r or not r.hasPermission():
        return []
    return list(json.loads(str(r.read(since_ms, LIMIT))))
