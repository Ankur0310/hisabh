"""Fingerprint unlock: the PIN kept behind a fingerprint (phone: Android's Keystore; laptop: a passkey's PRF
secret), unlocking as if typed. Android and the browser are stood in for; the PIN is invented."""

import base64
import os

import pytest

from pfos import config, security
from pfos.services import biometric, vault

PIN = "4321"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


@pytest.fixture
def app(client):
    client.post("/setup", data={"name": "Riya Kapoor", "pin": PIN, "confirm": PIN})
    security.lockout.reset()
    yield client
    security.lockout.reset()


def _locked(client):
    client.post("/logout")
    assert client.get("/app", follow_redirects=False).status_code in (302, 303, 307, 401)


def test_touch_id_on_the_laptop(app):
    o = app.post("/api/v1/bio/touch/begin").json()
    assert o["rp"]["id"] == "localhost" and o["salt"]
    secret = os.urandom(32)
    cred = b64(os.urandom(16))
    bad = app.post(
        "/api/v1/bio/touch/finish", json={"challenge": o["challenge"], "id": cred, "prf": b64(secret), "pin": "0000"}
    )
    assert bad.status_code == 400 and "not your PIN" in bad.json()["detail"]
    o = app.post("/api/v1/bio/touch/begin").json()
    weak = app.post(
        "/api/v1/bio/touch/finish", json={"challenge": o["challenge"], "id": cred, "prf": b64(b"x" * 8), "pin": PIN}
    )
    assert weak.status_code == 400 and "safely" in weak.json()["detail"]
    o = app.post("/api/v1/bio/touch/begin").json()
    r = app.post(
        "/api/v1/bio/touch/finish", json={"challenge": o["challenge"], "id": cred, "prf": b64(secret), "pin": PIN}
    )
    assert r.status_code == 200 and len(r.json()["touch"]["keys"]) == 1
    assert PIN not in str(r.json()) and PIN not in (biometric.settings_store.get(biometric.TOUCH_KEYS) or "")

    _locked(app)
    vault.lock()
    page = app.get("/login").text
    assert "Unlock with fingerprint" in page and "unlock.js" in page
    opts = app.get("/login/touch/options").json()
    assert opts["keys"][0]["id"] == cred and opts["keys"][0]["salt"] == o["salt"]

    wrong = app.post("/login/touch", json={"id": cred, "prf": b64(os.urandom(32))})
    assert wrong.status_code == 401
    ok = app.post("/login/touch", json={"id": cred, "prf": b64(secret), "next": "/app/plan"})
    assert ok.status_code == 200 and ok.json()["go"] == "/app/plan"
    assert vault.is_unlocked() and app.get("/api/v1/bio").status_code == 200

    # a new PIN can't be put behind the old fingerprint without it: it turns off
    app.post("/settings/pin", data={"current": PIN, "pin": "9876", "confirm": "9876"})
    assert app.get("/api/v1/bio").json()["touch"]["keys"] == []


def test_a_challenge_is_used_once(app):
    o = app.post("/api/v1/bio/touch/begin").json()
    body = {"challenge": o["challenge"], "id": b64(b"k"), "prf": b64(os.urandom(32)), "pin": PIN}
    assert app.post("/api/v1/bio/touch/finish", json=body).status_code == 200
    assert app.post("/api/v1/bio/touch/finish", json=body).status_code == 400


class FakeAndroid:
    """Stands in for Biometric.java: the touch always succeeds unless told otherwise."""

    def __init__(self):
        self.kept = None
        self.cancel = False

    def status(self):
        return "ok"

    def isEnrolled(self):
        return self.kept is not None

    def enroll(self, pin):
        self.kept = pin
        return ""

    def unlock(self):
        if self.cancel:
            raise Exception("java.lang.Exception: Fingerprint operation cancelled by user.")
        return self.kept

    def forget(self):
        self.kept = None


def test_fingerprint_on_the_phone(app, monkeypatch):
    fake = FakeAndroid()
    monkeypatch.setattr(config, "DEVICE", "phone")
    monkeypatch.setattr(biometric, "_phone", lambda: fake)
    assert app.get("/api/v1/bio").json()["phone"] == {"available": True, "on": False, "why": "ok"}
    assert app.post("/api/v1/bio/phone/on", json={"pin": "1111"}).status_code == 400
    assert app.post("/api/v1/bio/phone/on", json={"pin": PIN}).json()["phone"]["on"]

    _locked(app)
    page = app.get("/login").text
    assert 'action="/login/fingerprint"' in page and 'data-auto="1"' in page

    fake.cancel = True
    r = app.post("/login/fingerprint", data={"next": "/"})
    assert r.status_code == 401 and "cancelled by user" in r.text and 'data-auto="0"' in r.text  # no asking in a loop
    fake.cancel = False
    r = app.post("/login/fingerprint", data={"next": "/"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app"

    app.post("/api/v1/bio/phone/off")
    assert fake.kept is None
