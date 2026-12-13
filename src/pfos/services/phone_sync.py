"""Phone sync: a read-only copy of your money for the hisabh phone app, over your home Wi-Fi only.

How it stays private:
- The app itself still runs on 127.0.0.1 only. Phone sync is off until you turn it on in Settings > Phone.
- When on, a second, tiny listener answers on your Wi-Fi at one path only (SNAPSHOT_PATH). It serves one thing:
  the snapshot, encrypted (AES-GCM) with a key that only the paired phone has (it came in the QR code).
  No pages, no changes, no uploads: nothing on the laptop can be read or changed through it.
- Each paired phone has its own token (only its hash is stored) and its own key. "Forget" a phone and its
  token stops working at once.
- Nothing goes to the internet: the phone asks the laptop directly on the same Wi-Fi.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import logging
import secrets
import socket
import threading
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pfos import settings_store

log = logging.getLogger(__name__)

SNAPSHOT_PATH = "/hisabh/snapshot"
SYNC_PATH = "/hisabh/sync"  # two-way: the phone's changes in, the laptop's out (both encrypted with the phone's key)
MAX_SYNC_BYTES = 64 * 1024 * 1024
DEFAULT_PORT = 8791
AAD = b"hisabh-phone-v1"
LINES_PER_ACCOUNT = 300
LINES_PER_PERSON = 60
SERVE_ALLOWED = False  # set by pfos.main.main(): tests and other tools never open a network listener

_server: ThreadingHTTPServer | None = None
_lock = threading.Lock()
_cache: dict[str, Any] = {}  # data generation -> compressed snapshot


# ---------------------------------------------------------------- settings: on/off, port, paired phones


def is_on() -> bool:
    return settings_store.get("phone_sync_on") == "1"


def port() -> int:
    try:
        return int(settings_store.get("phone_sync_port") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


def devices() -> list[dict[str, Any]]:
    try:
        return list(json.loads(settings_store.get("phone_devices") or "[]"))
    except ValueError:
        return []


def _save_devices(items: list[dict[str, Any]]) -> None:
    settings_store.set("phone_devices", json.dumps(items))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def pair(name: str = "My phone") -> dict[str, Any]:
    """A new phone: its id, token and key. Returns what goes into the QR code (shown once)."""
    dev_id = secrets.token_hex(4)
    token = secrets.token_urlsafe(24)
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    items = devices()
    items.append(
        {
            "id": dev_id,
            "name": (name or "My phone").strip()[:40],
            "token": _hash(token),
            "key": key,
            "added": date.today().isoformat(),
            "seen": "",
        }
    )
    _save_devices(items)
    return {
        "v": 1, "app": "hisabh", "hosts": lan_addresses(), "port": port(), "id": dev_id, "t": token, "k": key,
        "lid": laptop_id(),
    }  # fmt: skip


def laptop_id() -> str:
    """A random name for this copy of hisabh's data, so a phone can tell it from another copy answering on the
    same Wi-Fi (a second install on this laptop, or another computer). It says nothing about you."""
    lid = settings_store.get("phone_laptop_id") or ""
    if not lid:
        lid = secrets.token_hex(6)
        settings_store.set("phone_laptop_id", lid)
    return lid


def forget(dev_id: str) -> bool:
    items = devices()
    left = [d for d in items if d["id"] != dev_id]
    _save_devices(left)
    return len(left) != len(items)


def check(dev_id: str, token: str) -> dict[str, Any] | None:
    """The paired phone for this id and token, or None."""
    for d in devices():
        if d["id"] == dev_id and hmac.compare_digest(d["token"], _hash(token or "")):
            return d
    return None


def _mark_seen(dev_id: str) -> None:
    items = devices()
    for d in items:
        if d["id"] == dev_id:
            d["seen"] = datetime.now().strftime("%d %b %Y, %H:%M")
    _save_devices(items)


def lan_addresses() -> list[str]:
    """This laptop's address on the local network. Asking the system which interface would reach a private
    address answers at once and sends nothing; looking up the computer's own name can take seconds on macOS."""
    found: list[str] = []
    for probe in ("10.255.255.255", "192.168.255.255", "172.31.255.255"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
                u.connect((probe, 1))  # UDP connect picks the route; no packet is sent
                ip = u.getsockname()[0]
        except OSError:
            continue
        if ip not in found and _private(ip):
            found.append(ip)
    return found


FIREWALL = "/usr/libexec/ApplicationFirewall/socketfilterfw"


def firewall() -> str:
    """On a Mac: "blocks" if the firewall stops phones reaching this app, "on" or "off" otherwise.
    Empty when it can't tell (not a Mac). Only reads the firewall's settings; changes nothing."""
    import os
    import subprocess
    import sys

    if sys.platform != "darwin" or not os.path.exists(FIREWALL):
        return ""

    def ask(*args: str) -> str:
        try:
            r = subprocess.run([FIREWALL, *args], capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.SubprocessError):
            return ""
        return (r.stdout + r.stderr).lower()

    state = ask("--getglobalstate")
    if not state or "disabled" in state or "state = 0" in state:
        return "off" if state else ""
    if "enabled" in ask("--getblockall") or "state = 2" in state:
        return "blocks"
    exe = os.path.realpath(sys.executable)
    apps = [exe]
    if "/Python.framework/" in exe:  # the framework build listens as Python.app
        apps.append(exe.split("/bin/")[0] + "/Resources/Python.app")
    for app in apps:
        said = ask("--getappblocked", app)
        if "blocked" in said and "not blocked" not in said and "permitted" not in said:
            return "blocks"
    return "on"


def _private(ip: str) -> bool:
    a, b = (int(x) for x in ip.split(".")[:2])
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


# ---------------------------------------------------------------- the snapshot


def _plain(x: Any) -> Any:
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, Decimal):
        return float(x)
    return str(x)


def snapshot(s) -> dict[str, Any]:
    """Everything the phone shows, read-only, from the same views the laptop pages use."""
    from pfos.people import service as people
    from pfos.services import accounts as acct_svc
    from pfos.services import insights, ledger_sync
    from pfos.services import investments as inv_svc
    from pfos.views import ledger_view as lv

    if not lv.has_ledger(s):
        ledger_sync.ensure_fresh(s)
    today = date.today()
    accts = lv.my_accounts(s)
    owed, owe = lv.people_totals(s)
    out: dict[str, Any] = {
        "v": 1,
        "made": datetime.now().isoformat(timespec="minutes"),
        "owner": settings_store.get("owner_name", "") or "",
        "accounts": [
            {
                "code": a.code,
                "name": a.name,
                "group": a.group,
                "balance": a.balance_paise,
                "liability": a.is_liability,
                "as_of": a.as_of,
                "currency": a.currency,
                "own": a.own_minor,
            }
            for a in accts
        ],
        "total": lv.total_paise(accts),
        "owed": owed,
        "owe": owe,
    }
    months = []
    y, m = today.year, today.month
    for _ in range(12):
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        x = lv.month(s, start, end)
        months.append(
            {
                "ym": start.strftime("%Y-%m"),
                "label": start.strftime("%b %Y"),
                "income": x.income_paise,
                "spend": lv.fold(x.spend, keep=7),
                "invested": x.invested_paise,
                "repaid": x.repaid_paise,
            }
        )
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    out["months"] = [mo for mo in months if mo["income"] or mo["spend"] or mo["invested"]] or months[:1]
    out["lines"] = {
        a.code: [
            [x.date, x.title, x.text, x.goes_to, x.kind, x.amount_paise, x.balance_paise]
            for x in lv.account_lines(s, a.code, limit=LINES_PER_ACCOUNT)
        ]
        for a in accts
    }
    out["people"] = [
        {
            "key": v.person.key,
            "name": v.person.name,
            "owes_me": v.owes_me,
            "i_owe": v.i_owe,
            "lines": [list(x) for x in v.lines[-LINES_PER_PERSON:]][::-1],
        }
        for v in people.views(s)
        if v.owes_me or v.i_owe or v.lines
    ]
    items = inv_svc.summary(s, acct_svc.balances(s))
    flows = inv_svc.monthly_flows(s)
    out["investments"] = {
        "total": sum(i["invested"] for i in items),
        "platforms": [
            {
                "name": i["account"].name,
                "invested": i["invested"],
                "currency": i.get("currency", "INR"),
                "as_of": i.get("as_of"),
                "holdings": [
                    {
                        "name": h.get("name") or h["id"],
                        "id": h["id"],
                        "qty": h.get("qty"),
                        "invested": h.get("invested", 0),
                        "current": h.get("current"),
                    }
                    for h in i["holdings"]
                ],
            }
            for i in items
        ],
        "months": []
        if flows.get("empty")
        else [{"label": r["label"], "in": r["in"], "out": r["out"], "net": r["net"]} for r in flows["rows"][-24:]],
    }
    story = insights.build(s)
    out["story"] = (
        {}
        if story.get("empty")
        else {
            "rows": [
                {k: r.get(k) for k in ("label", "income", "spending", "invested", "saved", "networth")}
                for r in story.get("rows", [])[-24:]
            ],
            "where": story.get("where", []),
            "highlights": story.get("highlights", []),
        }
    )
    out["budgets"] = _budgets(s, today)
    return out


def _budgets(s, today: date) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from pfos.db.models import Transaction
    from pfos.services import budgets as budget_svc

    start = today.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1) - timedelta(days=1)
    from sqlalchemy.orm import selectinload

    q = select(Transaction).where(Transaction.date >= start, Transaction.date <= end)
    txns = list(s.scalars(q.options(selectinload(Transaction.splits))))
    prog = budget_svc.progress(s, txns, start, end)
    return [
        {"name": r["name"], "spent": r["spent"], "budget": r["budget"].amount_paise, "left": r["left"]}
        for r in prog["rows"]
    ]


def packed_snapshot() -> bytes:
    """The snapshot as compressed JSON, built once per change of the data."""
    from pfos.db.session import generation, session_scope

    g = str(generation())
    hit = _cache.get("g")
    if hit == g and "blob" in _cache:
        return bytes(_cache["blob"])
    with session_scope() as s:
        data = snapshot(s)
    blob = gzip.compress(json.dumps(data, default=_plain, separators=(",", ":")).encode())
    _cache.clear()
    _cache.update(g=g, blob=blob)
    return blob


def encrypt(key_b64: str, plain: bytes) -> dict[str, str]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = base64.urlsafe_b64decode(key_b64 + "=" * (-len(key_b64) % 4))
    nonce = secrets.token_bytes(12)
    sealed = AESGCM(key).encrypt(nonce, plain, AAD)
    return {
        "v": "1",
        "n": base64.b64encode(nonce).decode(),
        "c": base64.b64encode(sealed).decode(),
        "made": datetime.now().isoformat(timespec="minutes"),
    }


def decrypt(key_b64: str, box: dict[str, str]) -> dict[str, Any]:
    """The phone's side, in Python (for tests)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = base64.urlsafe_b64decode(key_b64 + "=" * (-len(key_b64) % 4))
    plain = AESGCM(key).decrypt(base64.b64decode(box["n"]), base64.b64decode(box["c"]), AAD)
    return dict(json.loads(gzip.decompress(plain)))


def sealed_for(dev_id: str, token: str) -> bytes | None:
    """The encrypted snapshot for a paired phone, or None if the id and token don't match."""
    d = check(dev_id, token)
    if d is None:
        return None
    box = encrypt(d["key"], packed_snapshot())
    _mark_seen(dev_id)
    return json.dumps(box).encode()


def seal(key_b64: str, data: dict[str, Any]) -> bytes:
    return json.dumps(encrypt(key_b64, gzip.compress(json.dumps(data, default=_plain).encode()))).encode()


def handle_sync(dev_id: str, token: str, body: bytes) -> bytes | None:
    """Two-way sync for a paired phone: its changes are merged here, the answer says what it must change."""
    from pfos.db.session import session_scope
    from pfos.sync import engine

    d = check(dev_id, token)
    if d is None:
        return None
    req = decrypt(d["key"], json.loads(body))
    with session_scope() as s:
        resp = engine.merge(s, req, me="laptop", them="phone")
    from pfos.services import ledger_sync

    with session_scope() as s:  # what the phone sent shows on the laptop's pages at once
        ledger_sync.ensure_fresh(s)
    _mark_seen(dev_id)
    return seal(d["key"], resp)


# ---------------------------------------------------------------- the Wi-Fi listener (one path, read-only)

_fails: dict[str, list[float]] = {}


class _Handler(BaseHTTPRequestHandler):
    server_version = "hisabh-phone"
    sys_version = ""

    def log_message(self, *args: Any) -> None:  # quiet: nothing about requests goes to the terminal
        return

    def _send(self, code: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server's name
        ip = self.client_address[0]
        if not _private(ip) and not ip.startswith("127."):
            return self._send(403, b'{"error":"home network only"}')
        if self.path.split("?")[0] == "/hisabh/hello":
            return self._send(200, json.dumps({"app": "hisabh", "v": 1, "lid": laptop_id()}).encode())
        if self.path.split("?")[0] != SNAPSHOT_PATH:
            return self._send(404, b'{"error":"not here"}')
        now = time.time()
        recent = [t for t in _fails.get(ip, []) if now - t < 600]
        if len(recent) >= 10:  # ten wrong tries in ten minutes: wait
            return self._send(429, b'{"error":"too many tries, wait a few minutes"}')
        auth = self.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        try:
            body = sealed_for(self.headers.get("X-Hisabh-Device", ""), token)
        except Exception:  # never crash the listener
            log.exception("phone snapshot failed")
            return self._send(500, b'{"error":"could not build the snapshot"}')
        if body is None:
            _fails[ip] = recent + [now]
            return self._send(401, b'{"error":"this phone is not paired"}')
        return self._send(200, body)

    def do_POST(self) -> None:  # noqa: N802
        ip = self.client_address[0]
        if not _private(ip) and not ip.startswith("127."):
            return self._send(403, b'{"error":"home network only"}')
        if self.path.split("?")[0] != SYNC_PATH:
            return self._send(405, b'{"error":"read only"}')
        now = time.time()
        recent = [t for t in _fails.get(ip, []) if now - t < 600]
        if len(recent) >= 10:
            return self._send(429, b'{"error":"too many tries, wait a few minutes"}')
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0 or size > MAX_SYNC_BYTES:
            return self._send(413, b'{"error":"bad size"}')
        auth = self.headers.get("Authorization", "")
        try:
            body = handle_sync(self.headers.get("X-Hisabh-Device", ""), auth[7:] if auth.startswith("Bearer ") else "",
                               self.rfile.read(size))  # fmt: skip
        except Exception:
            log.exception("phone sync failed")
            return self._send(500, b'{"error":"sync failed on the laptop"}')
        if body is None:
            _fails[ip] = recent + [now]
            return self._send(401, b'{"error":"this phone is not paired"}')
        return self._send(200, body)

    def do_PUT(self) -> None:  # noqa: N802
        self._send(405, b'{"error":"not here"}')

    do_DELETE = do_PATCH = do_PUT  # noqa: N815


def running() -> bool:
    return _server is not None


def start() -> str:
    """Start the listener if phone sync is on (and allowed in this process). Returns a short status."""
    global _server
    if not SERVE_ALLOWED:
        return "not-allowed"
    if not is_on():
        return "off"
    with _lock:
        if _server is not None:
            return "running"
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", port()), _Handler)  # noqa: S104 - home Wi-Fi, one read-only path
        except OSError as e:
            log.warning("Phone sync could not listen on port %s: %s", port(), e)
            return "busy"
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, name="phone-sync", daemon=True).start()
        _server = srv
        return "running"


def stop() -> None:
    global _server
    with _lock:
        if _server is not None:
            _server.shutdown()
            _server.server_close()
            _server = None
