"""The phone's side of two-way sync: pair with a laptop once, then sync on the same Wi-Fi.

The pairing text (or QR code) from the laptop's Settings > Phone holds the laptop's address, this phone's id and
token, and the key both use to encrypt what travels between them. It is kept in this device's settings only
(never synced to another device).
"""

from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.request
from typing import Any

from pfos import settings_store

PEER_KEY = "sync_peer"


class SyncError(Exception):
    """Something the person can act on: a message in plain words."""


def peer() -> dict[str, Any] | None:
    try:
        p = json.loads(settings_store.get(PEER_KEY) or "null")
    except ValueError:
        return None
    return p if isinstance(p, dict) else None


def pair(text: str) -> dict[str, Any]:
    try:
        p = json.loads(text.strip())
    except ValueError as e:
        raise SyncError("That isn't a hisabh pairing code. Copy it again from the laptop.") from e
    if not isinstance(p, dict) or p.get("app") != "hisabh" or not all(p.get(k) for k in ("id", "t", "k", "port")):
        raise SyncError("That isn't a hisabh pairing code. Copy it again from the laptop.")
    if not p.get("hosts"):
        raise SyncError("The laptop wasn't on a Wi-Fi network when it made this code. Connect it and pair again.")
    settings_store.set(PEER_KEY, json.dumps(p))
    return p


def forget() -> None:
    settings_store.set(PEER_KEY, "null")


def _post(url: str, p: dict[str, Any], body: bytes, timeout: float) -> bytes:
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"X-Hisabh-Device": p["id"], "Authorization": "Bearer " + p["t"], "Content-Type": "application/json"},
    )  # fmt: skip
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return bytes(r.read())


def sync_now(timeout: float = 60.0) -> dict[str, Any]:
    """One sync with the paired laptop. Returns {"changed": n, "report": [...]}; raises SyncError."""
    from pfos.db.session import session_scope
    from pfos.services.phone_sync import decrypt, encrypt
    from pfos.sync import engine

    p = peer()
    if not p:
        raise SyncError("This device isn't paired with a laptop yet.")
    with session_scope() as s:
        req = engine.request(s, peer="laptop")
    body = json.dumps(encrypt(p["k"], gzip.compress(json.dumps(req).encode()))).encode()
    last = "The laptop didn't answer. Check that both are on the same Wi-Fi and hisabh is open on the laptop."
    for host in p["hosts"]:
        base = host if str(host).startswith("http") else f"http://{host}:{p['port']}"
        try:
            raw = _post(base + "/hisabh/sync", p, body, timeout)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise SyncError(
                    "The laptop no longer knows this phone. Pair again from the laptop's Settings > Phone."
                ) from e
            if e.code == 429:
                raise SyncError("Too many tries. Wait a few minutes and sync again.") from e
            last = f"The laptop answered {e.code}. Try again; if it keeps happening, restart hisabh on the laptop."
            continue
        except (urllib.error.URLError, OSError, TimeoutError):
            continue
        resp = decrypt(p["k"], json.loads(raw))
        with session_scope() as s:
            done = engine.apply(s, resp, peer="laptop")
        _refresh_ledger()
        if host != p["hosts"][0]:  # remember the address that worked
            p["hosts"] = [host] + [h for h in p["hosts"] if h != host]
            settings_store.set(PEER_KEY, json.dumps(p))
        return done
    raise SyncError(last)


def _refresh_ledger() -> None:
    """Build the ledger from what just arrived, so Today, Money and People show it at once."""
    from pfos.db.session import session_scope
    from pfos.services import ledger_sync

    with session_scope() as s:
        ledger_sync.ensure_fresh(s)
