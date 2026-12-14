"""Feedback leaves only through the person's own browser, after they have seen the exact text."""

import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pfos import config
from pfos.web.routes import feedback

ROOT = Path(__file__).resolve().parents[1]


def test_feedback_shows_the_text_then_hands_it_to_github(logged_in):
    info = logged_in.get("/api/v1/feedback").json()
    assert info["kinds"] and "hisabh" in info["system"]
    d = logged_in.post(
        "/api/v1/feedback",
        json={"kind": "broke", "message": "Card import failed\nIt said no rows", "page": "/money", "system": True},
    ).json()
    assert d["title"] == "Something broke: Card import failed" and "Page: /money" in d["body"]
    url = urlparse(d["issue"])
    assert url.path == f"/{config.REPO}/issues/new"
    q = parse_qs(url.query)
    assert q["title"] == ["Something broke: Card import failed"]
    assert "It said no rows" in q["body"][0] and "hisabh" in q["body"][0]
    wa = urlparse(d["whatsapp"])  # the same note, for a tester with no GitHub account
    assert wa.netloc == "wa.me" and parse_qs(wa.query)["text"][0] == f"{d['title']}\n\n{d['body']}"


def test_feedback_without_system_details_and_with_email(logged_in, monkeypatch):
    monkeypatch.setattr(config, "FEEDBACK_EMAIL", "hello@example.com")
    d = logged_in.post("/api/v1/feedback", json={"kind": "idea", "message": "Dark mode toggle", "page": ""}).json()
    assert "Python" not in d["body"]
    assert d["mail"].startswith("mailto:hello@example.com?subject=An%20idea")


def test_compose_keeps_links_short():
    title, body = feedback.compose("idea", "x" * 20000, "", False)
    assert len(body) <= feedback.MAX_URL_BODY and title.startswith("An idea: ")


def test_installers_parse():
    for script in ("install.sh", "tools/install/hisabh"):
        assert subprocess.run(["sh", "-n", str(ROOT / script)]).returncode == 0
    for icon in ("hisabh.icns", "hisabh.ico", "hisabh.png"):
        assert (ROOT / "tools/install" / icon).stat().st_size > 1000
