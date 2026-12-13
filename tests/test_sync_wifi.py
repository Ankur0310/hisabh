"""Pairing and two-way sync through the real encrypted path (the Wi-Fi hop replaced by a direct call)."""

import json

from sqlalchemy import select
from tests.test_m4_learning import env  # noqa: F401
from tests.test_sync_engine import _seed_laptop, two  # noqa: F401

from pfos import config
from pfos.db import session as dbs
from pfos.db.models import Transaction
from pfos.services import phone_sync
from pfos.sync import client
from webcheck import said


def test_pair_sync_both_ways_and_report(two, tmp_path, monkeypatch):
    with two("laptop") as s:
        _seed_laptop(s)
    with two("laptop"):
        settings = phone_sync.pair("Test phone")
    settings["hosts"] = ["10.0.0.9"]

    def as_laptop(url, p, body, timeout):
        assert url == f"http://10.0.0.9:{settings['port']}/hisabh/sync"
        phone_dir = config.DATA_DIR
        monkeypatch.setattr(config, "DATA_DIR", tmp_path / "laptop")
        monkeypatch.setattr(config, "DB_PATH", tmp_path / "laptop" / "finance.db")
        dbs.reset_engine()
        try:
            out = phone_sync.handle_sync(p["id"], p["t"], body)
            assert phone_sync.handle_sync(p["id"], "wrong", body) is None
            return out
        finally:
            monkeypatch.setattr(config, "DATA_DIR", phone_dir)
            monkeypatch.setattr(config, "DB_PATH", phone_dir / "finance.db")
            dbs.reset_engine()

    monkeypatch.setattr(client, "_post", as_laptop)
    monkeypatch.setattr(
        client,
        "_hello",
        lambda base, timeout=0: (
            {"app": "hisabh", "lid": settings["lid"]} if base.endswith("10.0.0.9:" + str(settings["port"])) else None
        ),
    )
    from pfos.db.models import Setting

    with two("phone") as s:  # as the phone app leaves it: setup finished, no tour, no import
        s.merge(Setting(key="onboarding", value="finished"))
    with two("phone"):
        client.pair(json.dumps(settings))
        done = client.sync_now()
    assert done["changed"] > 0 and not done["report"]
    from pfos.views import ledger_view as lv

    with two("phone") as s:  # a phone set up for syncing (setup finished, no import pages) gets its ledger built
        assert lv.has_ledger(s) and any(a.name == "Demo bank" for a in lv.my_accounts(s))
    with two("phone") as s:
        t = s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1"))
        assert t is not None
        t.note = "added on the phone"
    with two("phone"):
        client.sync_now()
    with two("laptop") as s:
        assert s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1")).note == "added on the phone"
        from pfos.sync import engine

        assert engine.recent(s, 1)[0]["got"] >= 1  # the laptop's log says what came in


def test_phone_page_on_a_phone_pairs_by_text(env, monkeypatch):
    c, _, _ = env
    monkeypatch.setattr(config, "DEVICE", "phone")
    assert c.get("/api/v1/phone").json()["device"] == "phone"
    bad = said(c.post("/settings/phone/peer", data={"text": "hello"}))
    assert "a hisabh pairing code" in bad
    ok = json.dumps(
        {"v": 1, "app": "hisabh", "hosts": ["10.0.0.9"], "port": 8791, "id": "ab", "t": "tok", "k": "a" * 43}
    )
    monkeypatch.setattr(client, "_hello", lambda base, timeout=0: None)
    monkeypatch.setattr(client, "my_addresses", lambda: ["10.0.0.20"])
    monkeypatch.setattr(client, "find_laptops", lambda port, mine: [])
    r = said(c.post("/settings/phone/peer", data={"text": ok}))
    assert "Couldn't find hisabh" in r  # paired, but the first sync could not reach the laptop
    assert c.get("/api/v1/phone").json()["peer"] == {"hosts": ["10.0.0.9"]}  # never the key or the token


def test_a_phone_starts_by_pairing_not_with_the_tour(client, monkeypatch):

    monkeypatch.setattr(config, "DEVICE", "phone")
    r = client.post("/setup", data={"name": "Riya", "pin": "4321", "confirm": "4321"}, follow_redirects=False)
    assert r.headers["location"] == "/app/settings/phone?first=1"
