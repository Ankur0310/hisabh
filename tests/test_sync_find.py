"""The phone finds the laptop again when its Wi-Fi address changed, and says plainly why when it can't."""

import json
import subprocess
import sys

import pytest

from pfos.services import phone_sync
from pfos.sync import client


@pytest.fixture
def paired(monkeypatch):
    store = {client.PEER_KEY: json.dumps({"app": "hisabh", "id": "d1", "t": "tok", "k": "key", "port": 8791,
                                          "hosts": ["192.168.1.5"]})}  # fmt: skip
    monkeypatch.setattr(client.settings_store, "get", store.get)
    monkeypatch.setattr(client.settings_store, "set", store.__setitem__)
    return store


def test_finds_the_laptop_at_its_new_address(paired, monkeypatch):
    monkeypatch.setattr(client, "my_addresses", lambda: ["192.168.1.20"])
    opened = []

    def connect(addr, timeout):
        opened.append(addr[0])
        if addr[0] != "192.168.1.33":
            raise OSError("closed")

        class Conn:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return Conn()

    monkeypatch.setattr(client.socket, "create_connection", connect)
    monkeypatch.setattr(
        client, "_hello", lambda base, timeout=0: {"app": "hisabh"} if base.endswith("1.33:8791") else None
    )
    assert client.find_laptops(8791, ["192.168.1.20"]) == ["192.168.1.33"]
    assert "192.168.1.20" not in opened and len(opened) == 253


def test_sync_remembers_the_address_that_worked(paired, monkeypatch):
    monkeypatch.setattr(client, "my_addresses", lambda: ["192.168.1.20"])
    monkeypatch.setattr(client, "_hello", lambda base, timeout=0: None)
    monkeypatch.setattr(client, "find_laptops", lambda port, mine: ["192.168.1.33"])
    monkeypatch.setattr(client, "_hello", lambda base, timeout=0: {"app": "hisabh"} if "1.33" in base else None)
    posted = []

    def post(url, p, body, timeout):
        posted.append(url)
        raise OSError("stop here")

    monkeypatch.setattr(client, "_post", post)

    class S:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    import pfos.db.session as dbs
    from pfos.sync import engine

    monkeypatch.setattr(dbs, "session_scope", lambda: S())
    monkeypatch.setattr(engine, "request", lambda s, peer: {})
    monkeypatch.setattr(phone_sync, "encrypt", lambda k, b: {"x": 1})
    with pytest.raises(client.SyncError, match="stopped answering"):
        client.sync_now()
    assert posted == ["http://192.168.1.33:8791/hisabh/sync"]


def test_says_why_it_cant_find_the_laptop():
    assert "isn't on Wi-Fi" in client.not_found(["192.168.1.5"], [])
    assert "different network" in client.not_found(["192.168.1.5"], ["10.0.0.4"])
    msg = client.not_found(["192.168.1.5"], ["192.168.1.20"])
    assert "Couldn't find hisabh" in msg and "firewall" in msg


def test_no_laptop_on_this_wifi(paired, monkeypatch):
    monkeypatch.setattr(client, "_hello", lambda base, timeout=0: None)
    monkeypatch.setattr(client, "my_addresses", lambda: [])
    with pytest.raises(client.SyncError, match="isn't on Wi-Fi"):
        client.sync_now()


@pytest.mark.parametrize(
    ("answers", "want"),
    [
        ({"--getglobalstate": "Firewall is disabled. (State = 0)"}, "off"),
        (
            {
                "--getglobalstate": "Firewall is enabled. (State = 1)",
                "--getblockall": "Block all DISABLED!",
                "--getappblocked": "The application is blocked",
            },
            "blocks",
        ),  # fmt: skip
        ({"--getglobalstate": "Firewall is enabled. (State = 1)", "--getblockall": "Block all ENABLED!"}, "blocks"),
        (
            {
                "--getglobalstate": "Firewall is enabled. (State = 1)",
                "--getblockall": "Block all DISABLED!",
                "--getappblocked": "The application is permitted",
            },
            "on",
        ),  # fmt: skip
    ],
)
def test_mac_firewall(monkeypatch, answers, want):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("os.path.exists", lambda p: True)

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, answers.get(cmd[1], ""), "")

    monkeypatch.setattr(subprocess, "run", run)
    assert phone_sync.firewall() == want


def test_not_a_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert phone_sync.firewall() == ""


def test_another_copy_of_hisabh_is_named(paired, monkeypatch):
    p = json.loads(paired[client.PEER_KEY])
    p["lid"] = "mine"
    paired[client.PEER_KEY] = json.dumps(p)
    monkeypatch.setattr(client, "_hello", lambda base, timeout=0: {"app": "hisabh", "lid": "other"})
    with pytest.raises(client.SyncError, match="different copy of hisabh is answering at 192.168.1.5"):
        client.sync_now()


def test_the_pairing_code_and_hello_name_this_copy(tmp_path, monkeypatch):
    store = {}
    monkeypatch.setattr(phone_sync.settings_store, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(phone_sync.settings_store, "set", store.__setitem__)
    monkeypatch.setattr(phone_sync, "lan_addresses", lambda: ["192.168.1.5"])
    code = phone_sync.pair("Test phone")
    assert code["lid"] == phone_sync.laptop_id() and len(code["lid"]) == 12
