"""Helpers for tests that save through the app's endpoints.

A save answers with a redirect to a screen of the app with ?msg= or ?error=; the app shows that text. These read
it from where the request ended up, so a test checks what the backend said, not how a page drew it.
"""

from urllib.parse import parse_qs, urlsplit


def said(r) -> str:
    """The message (msg or error) a save answered with, or '' if none."""
    q = parse_qs(urlsplit(str(r.url)).query)
    return " ".join(q.get("msg", []) + q.get("error", []))


def landed(r) -> str:
    """The app address the request ended on, without the query."""
    return urlsplit(str(r.url)).path


def owner_accounts(start: str = "2026-06-01") -> int:
    """The standard set of accounts for tests (what the old quick-setup button made)."""
    from datetime import date

    from pfos import settings_store
    from pfos.db.session import session_scope
    from pfos.services import accounts

    settings_store.set("history_start", start)
    with session_scope() as s:
        return accounts.create_owner_accounts(s, date.fromisoformat(start))


def questions(c, kind: str = "") -> list[dict]:
    """The Inbox questions (with their answer forms), optionally of one kind."""
    qs = c.get("/api/v1/inbox").json()["questions"]
    return [q for q in qs if not kind or q["kind"] == kind]


def form_keys(q: dict, name: str) -> list[str]:
    """Values of a field in a question's answer form: hidden ones and tick boxes."""
    f = q["form"]
    hidden = f["hidden"].get(name)
    vals = hidden if isinstance(hidden, list) else ([hidden] if hidden else [])
    return vals + [x["value"] for x in f.get("checks") or [] if x["name"] == name and x["value"] not in vals]


def text_of(q: dict) -> str:
    """Everything a question shows, as one string (to look for a name or a figure in it)."""
    import json

    return json.dumps(q, ensure_ascii=False)


def answer(c, txn_id: int, choice: str, scope: str = ""):
    """Give a transaction a type and category in the editor, the way the app does ("expense|12", "lent|").
    Returns the editor's JSON answer (its message says how many similar rows learned it)."""
    form = c.get(f"/api/v1/txn/{txn_id}").json()
    v = form["values"]
    txn_type, _, cat = choice.partition("|")
    kind = next((t["category"] for t in form["types"] if t["key"] == txn_type), "")
    body = {
        "txn_type": txn_type,
        "date": v["date"],
        "amount": str(v["amount"]),
        "account_id": v["account_id"],
        "description": v["description"],
        "payment_method": v["payment_method"],
        "note": v["note"] or "",
        "tags": v["tags"],
        "scope": scope,
    }
    if kind and cat:
        body[f"category_{kind}"] = cat
    r = c.post(f"/api/v1/txn/{txn_id}", json=body)
    assert r.status_code == 200, r.text
    return r.json()
