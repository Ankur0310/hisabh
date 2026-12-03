"""Updating the phone app from inside it (Android's Java side and GitHub replaced by stand-ins)."""

import json
import sys
import types

import pytest
from tests.test_m4_learning import env  # noqa: F401

from pfos import config
from pfos.services import app_update


class FakeUpdater:
    allowed = True
    installed: list[str] = []
    asked = 0

    @staticmethod
    def versionCode():
        return 7

    @staticmethod
    def versionName():
        return "0.1.7"

    @classmethod
    def canInstall(cls):
        return cls.allowed

    @classmethod
    def openInstallPermission(cls):
        cls.asked += 1

    @classmethod
    def install(cls, path):
        cls.installed.append(path)


@pytest.fixture
def android(monkeypatch, tmp_path):
    java = types.ModuleType("java")
    java.jclass = lambda name: FakeUpdater  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "java", java)
    monkeypatch.setenv("HOME", str(tmp_path))
    FakeUpdater.allowed, FakeUpdater.installed, FakeUpdater.asked = True, [], 0
    published = {
        "version.json": json.dumps({"code": 9, "name": "0.1.9"}).encode(),
        "hisabh.apk": b"PK" + b"\0" * 2_000_000,
    }
    monkeypatch.setattr(app_update, "_fetch", lambda url, timeout: published[url.rsplit("/", 1)[1]])
    return published


def test_on_the_laptop_there_is_nothing_to_update():
    assert app_update.current() is None and not app_update.available()
    with pytest.raises(app_update.UpdateError):
        app_update.check()


def test_check_and_install(android, tmp_path):
    r = app_update.check()
    assert r["newer"] and r["current"]["name"] == "0.1.7" and r["latest"]["name"] == "0.1.9"
    FakeUpdater.allowed = False
    with pytest.raises(app_update.UpdateError, match="Allow from this source"):
        app_update.install()
    assert FakeUpdater.asked == 1 and not FakeUpdater.installed
    FakeUpdater.allowed = True
    assert "installer is open" in app_update.install()
    assert FakeUpdater.installed == [str(tmp_path / "updates" / "hisabh.apk")]


def test_a_broken_download_is_not_installed(android):
    android["hisabh.apk"] = b"<html>not found</html>"
    with pytest.raises(app_update.UpdateError, match="isn't an app"):
        app_update.install()
    assert not FakeUpdater.installed


def test_phone_page_offers_the_update(env, android, monkeypatch):
    c, _, _ = env
    monkeypatch.setattr(config, "DEVICE", "phone")
    page = c.get("/settings/phone").text
    assert "This is hisabh 0.1.7" in page and "Check for updates" in page
    r = c.post("/settings/phone/update/check", follow_redirects=True).text
    assert "hisabh 0.1.9 is ready" in r and "Update now" in r
    r = c.post("/settings/phone/update/install", follow_redirects=True).text
    assert "installer is open" in r
    android["version.json"] = json.dumps({"code": 7, "name": "0.1.7"}).encode()
    assert "newest version" in c.post("/settings/phone/update/check", follow_redirects=True).text


def test_an_unsigned_build_is_not_offered(android):
    android["version.json"] = json.dumps({"code": 9, "name": "0.1.9", "signed": False}).encode()
    with pytest.raises(app_update.UpdateError, match="signing key"):
        app_update.check()
