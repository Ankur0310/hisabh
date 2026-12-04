"""Phone sync: pairing, the encrypted read-only snapshot, and the one-path Wi-Fi listener."""

import json
import socket
import urllib.error
import urllib.request

from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.session import session_scope
from pfos.services import ledger_sync, phone_sync


def _ready(c, ids):
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        ledger_sync.rebuild(s)


def test_pair_seal_and_open(env):
    c, ids, _ = env
    _ready(c, ids)
    settings_store.set("phone_sync_on", "1")
    qr = phone_sync.pair("Test phone")
    assert set(qr) >= {"id", "t", "k", "port", "hosts"}
    assert phone_sync.devices()[0]["token"] != qr["t"]  # only the hash is kept
    assert phone_sync.sealed_for(qr["id"], "wrong") is None
    box = json.loads(phone_sync.sealed_for(qr["id"], qr["t"]))
    assert "SBI" not in json.dumps(box)  # encrypted: nothing readable in transit
    data = phone_sync.decrypt(qr["k"], box)
    assert any(a["name"] == "SBI savings" for a in data["accounts"])
    assert data["lines"] and data["months"] and "investments" in data
    assert phone_sync.devices()[0]["seen"]
    assert phone_sync.forget(qr["id"]) and phone_sync.sealed_for(qr["id"], qr["t"]) is None


def test_listener_serves_one_path_only(env, monkeypatch):
    c, ids, _ = env
    _ready(c, ids)
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        free = sk.getsockname()[1]
    settings_store.set("phone_sync_on", "1")
    settings_store.set("phone_sync_port", str(free))
    monkeypatch.setattr(phone_sync, "SERVE_ALLOWED", True)
    qr = phone_sync.pair()
    assert phone_sync.start() == "running"
    try:
        base = f"http://127.0.0.1:{free}"

        def get(path, headers=None):
            req = urllib.request.Request(base + path, headers=headers or {})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        assert get("/hisabh/hello")[0] == 200
        assert get("/")[0] == 404 and get("/settings")[0] == 404
        assert get(phone_sync.SNAPSHOT_PATH)[0] == 401
        code, body = get(phone_sync.SNAPSHOT_PATH, {"X-Hisabh-Device": qr["id"], "Authorization": "Bearer " + qr["t"]})
        assert code == 200 and phone_sync.decrypt(qr["k"], json.loads(body))["accounts"]
        req = urllib.request.Request(base + phone_sync.SNAPSHOT_PATH, data=b"x", method="POST")
        try:
            urllib.request.urlopen(req, timeout=10)
            raise AssertionError("POST should be refused")
        except urllib.error.HTTPError as e:
            assert e.code == 405
    finally:
        phone_sync.stop()
    assert not phone_sync.running()


def test_pairing_a_phone_makes_a_qr_text(env):
    c, _, _ = env
    assert c.get("/api/v1/phone").json()["on"] is False
    r = c.post("/api/v1/phone/pair", json={"name": "Mine"})
    assert r.status_code == 409 and "Turn phone sync on first" in r.text
    c.post("/settings/phone/switch", data={"on": "1"})
    qr = json.loads(c.post("/api/v1/phone/pair", json={"name": "Mine"}).json()["text"])
    assert qr["app"] == "hisabh" and qr["k"] and qr["t"]
    assert phone_sync.devices()[0]["name"] == "Mine"
    listed = c.get("/api/v1/phone").json()["devices"]
    assert [d["name"] for d in listed] == ["Mine"] and set(listed[0]) == {"id", "name", "added", "seen"}  # no key
    c.post("/settings/phone/switch", data={"on": "0"})
    assert not phone_sync.is_on()
