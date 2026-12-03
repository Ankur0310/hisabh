"""Update the phone app from inside it: check the "phone-latest" GitHub release, download the newer hisabh.apk
into the app's private folder, and hand it to Android's installer (which asks you to confirm).

Only on the phone (inside the Android app, where Java is reachable through Chaquopy). An update keeps your data,
PIN and pairing as long as every APK is signed with the same key (see mobile/README.md).
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any

RELEASE = "https://github.com/Ankur0310/hisabh/releases/download/phone-latest/"


class UpdateError(Exception):
    """A plain-words reason the update could not go ahead."""


def _updater() -> Any:
    try:
        from java import jclass  # only inside the Android app (Chaquopy)
    except ImportError:
        return None
    return jclass("in.hisabh.phone.Updater")


def available() -> bool:
    return _updater() is not None


def current() -> dict[str, Any] | None:
    """This app's version, or None when not running inside the Android app."""
    u = _updater()
    if u is None:
        return None
    return {"code": int(u.versionCode()), "name": str(u.versionName())}


def _fetch(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "hisabh-phone"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return bytes(r.read())


def latest(timeout: float = 15.0) -> dict[str, Any]:
    """The newest published version: {"code", "name", "built", "notes"}."""
    try:
        data = json.loads(_fetch(RELEASE + "version.json", timeout))
    except Exception as e:
        raise UpdateError("Couldn't reach GitHub to check for updates. Check the internet connection.") from e
    if not isinstance(data, dict) or "code" not in data:
        raise UpdateError("The update information on GitHub looks wrong. Try again later.")
    return data


def check() -> dict[str, Any]:
    """{"current", "latest", "newer"} for the Settings page."""
    cur = current()
    if cur is None:
        raise UpdateError("Updates are checked from inside the phone app.")
    new = latest()
    newer = int(new["code"]) > int(cur["code"])
    if newer and new.get("signed") is False:
        raise UpdateError(
            f"hisabh {new.get('name', '')} is out, but it was built without the signing key, so Android won't install "
            "it over this app. Add the two signing secrets on GitHub (see mobile/README.md); the next build updates "
            "from here."
        )
    return {"current": cur, "latest": new, "newer": newer}


def install(timeout: float = 300.0) -> str:
    """Download the newest APK and open Android's installer. Returns what to tell the person."""
    u = _updater()
    if u is None:
        raise UpdateError("Updates are installed from inside the phone app.")
    if not bool(u.canInstall()):
        u.openInstallPermission()
        raise UpdateError(
            "Android needs your OK once: switch on “Allow from this source” for hisabh, come back, and tap "
            "Update now again."
        )
    folder = Path(os.environ.get("HOME") or ".") / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    apk = folder / "hisabh.apk"
    try:
        data = _fetch(RELEASE + "hisabh.apk", timeout)
    except Exception as e:
        raise UpdateError("The download didn't finish. Check the internet connection and try again.") from e
    if len(data) < 1_000_000 or data[:2] != b"PK":  # an APK is a zip of several MB
        raise UpdateError("The downloaded file isn't an app. Try again later.")
    apk.write_bytes(data)
    u.install(str(apk))
    return "Android's installer is open: tap Update. hisabh restarts with your data as it was."
