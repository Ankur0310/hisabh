import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _no_local_ai(monkeypatch):
    """Tests never reach an Ollama running on this computer: its answers and timing made results differ by machine."""
    from pfos.tagging import ai

    monkeypatch.setattr(ai, "HOST", "http://127.0.0.1:9")  # nothing listens there


@pytest.fixture
def client(tmp_path, monkeypatch):
    from pfos import config
    from pfos.db import session

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "finance.db")
    monkeypatch.setattr(config, "SECRET_PATH", tmp_path / ".session_secret")
    session.reset_engine()
    from pfos import security
    from pfos.services import vault

    security.lockout.reset()
    vault.lock()
    from pfos.main import create_app

    with TestClient(create_app()) as c:
        yield c
    session.reset_engine()


@pytest.fixture
def logged_in(client):
    client.post("/setup", data={"name": "Asha Verma", "pin": "4321", "confirm": "4321"})
    from pfos import settings_store

    settings_store.set("onboarding", "finished")  # most tests start from a set-up app; test_onboarding walks it
    return client
