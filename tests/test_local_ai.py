"""Local AI setup: Ollama missing, stopped, running with no usable model, or with models already there
(one is chosen without downloading anything); downloads with progress; a test on sample lines."""

import io
import json

import pytest

from pfos import settings_store
from pfos.tagging import ai, local_ai


def tags(*models):
    raw = []
    for name, size, fam in models:
        raw.append({"name": name, "size": size, "details": {"family": fam, "families": [fam], "parameter_size": "7B"}})
    return {"models": raw}


@pytest.fixture
def ollama(monkeypatch):
    """Pretend Ollama answers with the given /api/tags (or is down when None)."""
    box = {"tags": None, "installed": True}

    def call(path, payload=None, timeout=0):
        if box["tags"] is None:
            raise ai.AIUnavailable("connection refused")
        return box["tags"]

    monkeypatch.setattr(ai, "_call", call)
    monkeypatch.setattr(local_ai, "installed", lambda: box["installed"])
    local_ai.PULL.update(state="idle", error="")
    return box


def test_missing_and_stopped(logged_in, ollama):
    ollama["installed"] = False
    assert local_ai.state().state == "missing"
    page = logged_in.get("/ai").text
    assert "Download Ollama" in page and "Check again" in page
    assert "Set it up first" in logged_in.get("/inbox").text
    ollama["installed"] = True
    assert local_ai.state().state == "stopped"
    assert "installed but not running" in logged_in.get("/ai").text


def test_running_with_only_an_embedding_model_offers_a_download(logged_in, ollama, monkeypatch):
    ollama["tags"] = tags(("nomic-embed-text:latest", 274e6, "nomic-bert"))
    monkeypatch.setattr(local_ai, "memory_gb", lambda: 8.0)
    st = local_ai.state()
    assert st.state == "empty" and st.others == ["nomic-embed-text:latest"]
    assert st.recommended[0] == "llama3.2:3b"  # 8 GB of memory: the small one first
    page = logged_in.get("/ai").text
    assert "nomic-embed-text:latest is for other jobs" in page and "llama3.2:3b" in page and "suggested" in page


def test_a_model_already_there_is_used_without_downloading(logged_in, ollama):
    ollama["tags"] = tags(("mistral:7b", 4.1e9, "llama"), ("llama3.1:8b", 4.9e9, "llama"), ("bge-m3", 1e9, "bert"))
    st = local_ai.state()
    assert st.ready and st.chosen == "llama3.1:8b" and "isn't downloaded" in st.note
    assert settings_store.get("ai_model") == "llama3.1:8b" and ai.model() == "llama3.1:8b"
    assert [m.name for m in st.models] == ["mistral:7b", "llama3.1:8b"]
    page = logged_in.get("/ai").text
    assert "Using <strong>llama3.1:8b</strong>" in page and "Use a different model" in page
    assert "Set it up first" not in logged_in.get("/inbox").text

    r = logged_in.post("/ai/model", data={"model": "mistral:7b"})
    assert "The app now uses mistral:7b" in r.text and ai.model() == "mistral:7b"
    r = logged_in.post("/ai/model", data={"model": "something-else"})
    assert "Pick one of the models listed" in r.text and ai.model() == "mistral:7b"


def test_download_with_progress(logged_in, ollama, monkeypatch):
    ollama["tags"] = tags()
    lines = [
        {"status": "pulling manifest"},
        {"status": "pulling abc", "total": 1000, "completed": 400},
        {"status": "pulling abc", "total": 1000, "completed": 1000},
        {"status": "success"},
    ]
    body = io.BytesIO(b"\n".join(json.dumps(x).encode() for x in lines))
    monkeypatch.setattr(local_ai.urllib.request, "urlopen", lambda req, timeout=0: body)
    monkeypatch.setattr(
        local_ai.threading,
        "Thread",
        lambda target, args, daemon: type("T", (), {"start": lambda self: target(*args)})(),
    )
    r = logged_in.post("/ai/pull", data={"model": "qwen2.5:7b"})
    assert "Downloading qwen2.5:7b" in r.text
    assert local_ai.PULL["state"] == "done" and local_ai.PULL["done"] == 1000 and ai.model() == "qwen2.5:7b"
    assert "Pick one of the suggested" in logged_in.post("/ai/pull", data={"model": "evil:1b"}).text


def test_try_it_on_sample_lines(logged_in, ollama, monkeypatch):
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    monkeypatch.setattr(
        ai,
        "classify",
        lambda items, keys, examples=None: [
            {"id": "1", "keys": [{"key": "food.delivery", "confidence": 0.9}], "reason": "Swiggy"},
            {"id": "2", "keys": [{"key": "bills.electricity", "confidence": 0.9}]},
            {"id": "3", "keys": [{"key": "health.pharmacy", "confidence": 0.7}]},
        ],
    )
    page = logged_in.post("/ai/test").text
    assert "It works." in page and "Food delivery" in page and "Pharmacy" in page


def test_setup_reading_step_shows_the_setup(client, ollama):
    client.post("/setup", data={"name": "Asha Verma", "pin": "4321", "confirm": "4321"})
    page = client.get("/welcome/read").text
    assert "Set up the local AI" in page and "Inbox › Local AI" in page


def test_ai_progress_is_shown_live(logged_in, ollama, monkeypatch):
    from pfos.tagging import engine

    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    monkeypatch.setitem(engine.STATUS, "state", "running")
    monkeypatch.setitem(engine.STATUS, "groups", 40)
    monkeypatch.setitem(engine.STATUS, "done", 12)
    monkeypatch.setitem(engine.STATUS, "sure", 8)
    monkeypatch.setitem(engine.STATUS, "applied", 8)
    monkeypatch.setitem(engine.STATUS, "model", "qwen2.5:7b")
    for page in (logged_in.get("/ai").text, logged_in.get("/inbox").text):
        assert "The AI is sorting payees" in page and 'id="run-done">12<' in page and 'id="run-groups">40<' in page
        assert 'id="run-applied">8<' in page and "window.hisabhRun" in page
    s = logged_in.get("/ai/status").json()
    assert s["run"]["done"] == 12 and s["run"]["groups"] == 40
    monkeypatch.setitem(engine.STATUS, "state", "done")
    monkeypatch.setitem(engine.STATUS, "finished", 1.0)
    monkeypatch.setitem(engine.STATUS, "suggested", 3)
    page = logged_in.get("/ai").text
    assert "Last run: 8 lines given the AI's category, 3 kept as its best guess" in page
