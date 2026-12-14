"""While the local AI sorts, pages and its progress polling never rebuild the ledger under it (that kept
the database busy and its writes failed with "database is locked"); the first page after it rebuilds."""

from pfos.services import ledger_sync
from pfos.tagging import engine


def test_no_rebuild_while_the_ai_runs_or_for_progress_polls(logged_in, monkeypatch):
    calls = []
    monkeypatch.setattr(ledger_sync, "ensure_fresh", lambda s: calls.append(1) or False)
    monkeypatch.setattr(ledger_sync, "has_ledger", lambda s: True)
    monkeypatch.setitem(engine.STATUS, "state", "running")
    logged_in.get("/inbox")
    logged_in.get("/ai/status")
    assert calls == []
    monkeypatch.setitem(engine.STATUS, "state", "done")
    logged_in.get("/review/ai/status")
    assert calls == []  # a progress poll, even after
    logged_in.get("/inbox")
    assert calls == [1]  # the page that opens when it finishes


def test_writes_wait_instead_of_failing():
    from pfos.db.session import get_engine

    eng = get_engine()
    with eng.connect() as c:
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() >= 30_000


def test_the_first_build_does_not_wait_for_the_ai(logged_in, monkeypatch):
    """Right after a first import the AI job is running; Today must not stay empty until it ends."""
    calls = []
    monkeypatch.setattr(ledger_sync, "ensure_fresh", lambda s: calls.append(1) or False)
    monkeypatch.setattr(ledger_sync, "has_ledger", lambda s: False)
    monkeypatch.setitem(engine.STATUS, "state", "running")
    logged_in.get("/inbox")
    assert calls == [1]
