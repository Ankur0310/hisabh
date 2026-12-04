"""The AI's answers wait in memory for the owner's OK; saving writes the ticked ones as categories and the
rest as best guesses, in one go; dropping them changes nothing."""

from datetime import date

from sqlalchemy import select
from tests.test_local_ai import ollama, tags  # noqa: F401

from pfos.db.models import Account, Category, Rule, Transaction
from pfos.db.session import session_scope
from pfos.tagging import engine
from webcheck import said


def _proposals(monkeypatch):
    with session_scope() as s:
        a = s.scalar(select(Account).where(Account.name == "Test savings"))
        if a is None:
            a = Account(name="Test savings", kind="bank", source_parser="generic_bank", opening_date=date(2026, 1, 1))
            s.add(a)
            s.flush()
        rows = [
            Transaction(
                account_id=a.id,
                date=date(2026, 11, d),
                amount_paise=500_00,
                direction="out",
                txn_type="unclassified",
                raw_narration=f"UPI/DR/{d}/{who}",
                tag_source="builtin_rule",
                review_status="needs_review",
            )
            for d, who in ((3, "CAFE"), (4, "CAFE"), (5, "MYSTERY"))
        ]
        s.add_all(rows)
        s.flush()
        shop = s.scalar(select(Category.id).where(Category.name == "Shopping"))
        ids = [t.id for t in rows]
    props = [
        dict(
            gid=0,
            name="CAFE",
            text="UPI/DR/3/CAFE",
            dir="out",
            ids=ids[:2],
            count=2,
            total=1000_00,
            txn_type="expense",
            cat_id=shop,
            label="Shopping",
            conf=0.95,
            sure=True,
            why="",
        ),
        dict(
            gid=1,
            name="MYSTERY",
            text="UPI/DR/5/MYSTERY",
            dir="out",
            ids=ids[2:],
            count=1,
            total=500_00,
            txn_type="expense",
            cat_id=shop,
            label="Shopping",
            conf=0.4,
            sure=False,
            why="Not sure enough",
        ),
    ]
    monkeypatch.setattr(engine, "PROPOSALS", props)
    monkeypatch.setitem(engine.STATUS, "state", "review")
    monkeypatch.setitem(engine.STATUS, "sure", 1)
    monkeypatch.setitem(engine.STATUS, "unsure", 1)
    return ids, shop


def test_answers_wait_then_ticked_ones_are_saved(logged_in, ollama, monkeypatch):  # noqa: F811
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    ids, shop = _proposals(monkeypatch)
    ai = logged_in.get("/api/v1/ai").json()
    assert ai["run"]["state"] == "review" and [p["sure"] for p in ai["proposals"]] == [True, False]
    assert ai["proposals"][1]["why"] == "Not sure enough"
    r = logged_in.post("/ai/save", data={"g": ["0"], "c_0": f"expense|{shop}", "next": "/ai"})
    assert "Saved 2 lines and 1 payee rule for next time" in said(r) and "1 kept as the AI" in said(r)
    with session_scope() as s:
        a, b, c = (s.get(Transaction, i) for i in ids)
        assert a.category_id == b.category_id == shop and a.tag_source == "learned_rule"
        assert c.tag_source != "learned_rule" and c.ai_suggestion.startswith("expense|")
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == a.counterparty_key))
        assert rule is not None and rule.category_id == shop and rule.direction == "out"
    assert engine.STATUS["state"] == "done" and engine.PROPOSALS == []


def test_a_corrected_answer_is_saved_as_yours_and_remembered(logged_in, ollama, monkeypatch):  # noqa: F811
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    ids, shop = _proposals(monkeypatch)
    ai = logged_in.get("/api/v1/ai").json()
    assert ai["proposals"][1]["gid"] == 1 and ai["proposals"][1]["groups"][0]["label"] == "The AI's answers"
    with session_scope() as s:
        food = s.scalar(select(Category.id).where(Category.name == "Food & Dining"))
    r = logged_in.post("/ai/save", data={"g": ["1"], "c_1": f"expense|{food}", "next": "/ai"})
    assert "with your own answer" in said(r)
    with session_scope() as s:
        m = s.get(Transaction, ids[2])
        assert m.category_id == food and m.tag_source == "owner" and m.review_status == "reviewed"
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == m.counterparty_key))
        assert rule is not None and rule.category_id == food
        # a nonsense choice is ignored: the AI's own answer is used
    _proposals(monkeypatch)
    r = logged_in.post("/ai/save", data={"g": ["0"], "c_0": "salary|999999", "next": "/ai"})
    assert "with your own answer" not in said(r)


def test_dropping_changes_nothing(logged_in, ollama, monkeypatch):  # noqa: F811
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    ids, _ = _proposals(monkeypatch)
    r = logged_in.post("/ai/discard", data={"next": "/ai"})
    assert "Nothing was changed" in said(r)
    with session_scope() as s:
        assert all(s.get(Transaction, i).tag_source == "builtin_rule" for i in ids)
        assert not any(s.get(Transaction, i).ai_suggestion for i in ids)
