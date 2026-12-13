"""The phone's side of two-way sync: pair with a laptop once, then sync on the same Wi-Fi.

The pairing text (or QR code) from the laptop's Settings > Phone holds the laptop's address, this phone's id and
token, and the key both use to encrypt what travels between them. It is kept in this device's settings only
(never synced to another device).
"""

from __future__ import annotations

import gzip
import json
import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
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


HELLO_TIMEOUT = 3.0  # is hisabh at this address? a tiny answer, so a short wait
SCAN_TIMEOUT = 0.6  # per address when looking through this Wi-Fi for the laptop


def _base(host: str, port: int) -> str:
    return host if str(host).startswith("http") else f"http://{host}:{port}"


def _hello(base: str, timeout: float = HELLO_TIMEOUT) -> dict[str, Any] | None:
    """What hisabh's phone listener says at this address (its name and which copy of hisabh it is), or None."""
    try:
        with urllib.request.urlopen(base + "/hisabh/hello", timeout=timeout) as r:
            said = json.loads(r.read() or b"{}")
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        return None
    return said if isinstance(said, dict) and said.get("app") == "hisabh" else None


def _mine(said: dict[str, Any] | None, p: dict[str, Any]) -> bool:
    """Is this the copy of hisabh this phone paired with? (Codes from before the copy had a name: any copy.)"""
    if not said:
        return False
    return not p.get("lid") or not said.get("lid") or said.get("lid") == p["lid"]


def my_addresses() -> list[str]:
    """This device's own address on the Wi-Fi (empty when it is on mobile data only)."""
    from pfos.services.phone_sync import lan_addresses

    return lan_addresses()


def _net(ip: str) -> str:
    return ".".join(str(ip).split(".")[:3])


def find_laptops(port: int, mine: list[str]) -> list[str]:
    """Look through this Wi-Fi (the 254 addresses next to this phone's) for hisabh's phone listener.
    The laptop's address can change after a restart or a router reboot; the pairing code only had the old one."""

    def opens(ip: str) -> str | None:
        try:
            with socket.create_connection((ip, port), timeout=SCAN_TIMEOUT):
                pass
        except OSError:
            return None
        return ip if _hello(_base(ip, port)) is not None else None

    found: list[str] = []
    for me in mine:
        net = _net(me)
        ips = [f"{net}.{i}" for i in range(1, 255) if f"{net}.{i}" != me]
        with ThreadPoolExecutor(max_workers=64) as pool:
            found += [ip for ip in pool.map(opens, ips) if ip and ip not in found]
    return found


def not_found(saved: list[str], mine: list[str]) -> str:
    if not mine:
        return "This phone isn't on Wi-Fi. Turn Wi-Fi on and join the same network as the laptop."
    old = [h for h in saved if not str(h).startswith("http")]
    if old and not any(_net(h) == _net(m) for h in old for m in mine):
        return (
            f"This phone is on a different network ({mine[0]}) from the laptop ({old[0]}). "
            "Join the same Wi-Fi on both, not a guest network or a second router, and sync again."
        )
    return (
        "Couldn't find hisabh on this Wi-Fi. On the laptop: keep hisabh open with phone sync on (Settings > Phone). "
        "On a Mac, Settings > Phone there also says if the firewall is blocking it. "
        "Some routers keep devices apart (guest mode or 'AP isolation'); if so, turn that off."
    )


def another_copy(host: str) -> str:
    return (
        f"A different copy of hisabh is answering at {host}, not the one this phone is paired with. "
        "If hisabh is open twice on the laptop (for example ./run.sh and the installed app), close one and sync "
        "again; otherwise pair again from the copy you use."
    )


def sync_now(timeout: float = 120.0) -> dict[str, Any]:
    """One sync with the paired laptop. Returns {"changed": n, "report": [...]}; raises SyncError.

    First the addresses it had; if none answers, it looks through this Wi-Fi for the laptop, and remembers
    the address that worked."""
    from pfos.db.session import session_scope
    from pfos.services.phone_sync import decrypt, encrypt
    from pfos.sync import engine

    p = peer()
    if not p:
        raise SyncError("This device isn't paired with a laptop yet.")
    port = int(p["port"])
    saved = [str(h) for h in p.get("hosts") or []]
    said = {h: _hello(_base(h, port)) for h in saved}
    hosts = [h for h in saved if _mine(said[h], p)]
    other = [h for h in saved if said[h] and h not in hosts]
    scanned = False
    if not hosts:
        mine = my_addresses()
        found = find_laptops(port, mine) if mine else []
        hosts = [h for h in found if _mine(_hello(_base(h, port)), p)]
        other += [h for h in found if h not in hosts and h not in other]
        scanned = True
        if not hosts:
            if other:
                raise SyncError(another_copy(other[0]))
            raise SyncError(not_found(saved, mine))
    with session_scope() as s:
        req = engine.request(s, peer="laptop")
    body = json.dumps(encrypt(p["k"], gzip.compress(json.dumps(req).encode()))).encode()
    last = "The laptop stopped answering during the sync. Keep the phone near the Wi-Fi and sync again."
    for host in hosts:
        try:
            raw = _post(_base(host, port) + "/hisabh/sync", p, body, timeout)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                last = (
                    "The laptop no longer has this phone in its list (it was forgotten there, or a newer pairing "
                    "code was made and not scanned here). Pair again: on the laptop, Settings > Phone > Pair, and "
                    "scan that code on this phone. If hisabh may be open twice on the laptop, close one first."
                )
                if not scanned:
                    raise SyncError(last) from e
                continue  # another hisabh laptop on this Wi-Fi: try the next one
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
        if not saved or host != saved[0]:  # remember the address that worked
            p["hosts"] = [host] + [h for h in saved if h != host]
            settings_store.set(PEER_KEY, json.dumps(p))
        return done
    raise SyncError(last)


def _refresh_ledger() -> None:
    """Build the ledger from what just arrived, so Today, Money and People show it at once."""
    from pfos.db.session import session_scope
    from pfos.services import ledger_sync

    with session_scope() as s:
        ledger_sync.ensure_fresh(s)
