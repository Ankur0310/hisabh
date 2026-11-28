"""Feedback leaves only through the person's own browser, after they have seen the exact text."""

import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pfos import config
from pfos.web.routes import feedback

ROOT = Path(__file__).resolve().parents[1]


def test_feedback_shows_the_text_then_hands_it_to_github(logged_in):
    page = logged_in.get("/feedback", headers={"referer": "http://testserver/money?acct=x"})
    assert page.status_code == 200 and "Show me what will be sent" in page.text
    assert 'value="/money"' in page.text  # the page they came from, without its query
    assert 'href="/feedback"' in logged_in.get("/inbox").text  # in the menu

    r = logged_in.post(
        "/feedback",
        data={
            "kind": "broke",
            "message": "Card import failed\nIt said no rows",
            "page": "/money",
            "include_system": "1",
        },
    )
    assert "Ready to send" in r.text and "Nothing has left this computer yet" in r.text
    assert "Something broke: Card import failed" in r.text and "Page: /money" in r.text
    link = next(p.split('"')[0] for p in r.text.split('href="')[1:] if p.startswith("https://github.com/"))
    url = urlparse(link.replace("&amp;", "&"))
    assert url.path == f"/{config.REPO}/issues/new"
    q = parse_qs(url.query)
    assert q["title"] == ["Something broke: Card import failed"]
    assert "It said no rows" in q["body"][0] and "hisabh" in q["body"][0]


def test_feedback_without_system_details_and_with_email(logged_in, monkeypatch):
    monkeypatch.setattr(config, "FEEDBACK_EMAIL", "hello@example.com")
    r = logged_in.post("/feedback", data={"kind": "idea", "message": "Dark mode toggle", "page": ""})
    assert "Python" not in r.text.split("Ready to send")[1].split("</pre>")[0]
    assert "mailto:hello@example.com?subject=An%20idea" in r.text


def test_compose_keeps_links_short():
    title, body = feedback.compose("idea", "x" * 20000, "", False)
    assert len(body) <= feedback.MAX_URL_BODY and title.startswith("An idea: ")


def test_installers_parse():
    for script in ("install.sh", "tools/install/hisabh"):
        assert subprocess.run(["sh", "-n", str(ROOT / script)]).returncode == 0
    for icon in ("hisabh.icns", "hisabh.ico", "hisabh.png"):
        assert (ROOT / "tools/install" / icon).stat().st_size > 1000
