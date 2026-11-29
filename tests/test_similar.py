"""Nearest match: payees like ones you already answered are sorted from your answers, before the AI."""

from datetime import date

from sqlalchemy import select
from tests.test_m4_learning import FakeAI, env, imp, statement  # noqa: F401

from pfos.db.models import Transaction
from pfos.db.session import session_scope
from pfos.tagging import ai, engine, local_ai, similar
from pfos.tagging.similar import Answer, Index, clean


def test_clean_keeps_the_payee_words():
    assert clean("UPI/DR/6123/SRI SAI TEA STALL/YESB/paytmqr28100505@paytm/UPI") == "SRI SAI TEA STALL"
    assert clean("POS 4521XXXX1234 APOLLO PHARMACY LTD") == "APOLLO PHARMACY"


def _past():
    def ans(key, name, text, direction, txn_type, cat):
        return Answer(key, name, text, direction, txn_type, cat)

    return [
        ans(
            "NEWBALAJIMEDICAL", "New Balaji Medical", "UPI/DR/1/NEW BALAJI MEDICAL/YESB/q1@ybl/UPI", "out", "expense", 5
        ),
        ans(
            "NEWBALAJIMEDICALS",
            "New Balaji Medicals",
            "UPI/DR/1/NEW BALAJI MEDICALS/YESB/q3@ybl/UPI",
            "out",
            "expense",
            5,
        ),
        ans("KRISHNASWEETS", "Krishna Sweets", "UPI/DR/1/KRISHNA SWEETS/YESB/q2@ybl/UPI", "out", "expense", 7),
        ans("ACMETECH", "Acme Tech", "NEFT*HSBC*ACME TECH", "in", "income", 9),
    ]


def test_letters_only_catch_near_identical_spellings():
    ix = Index(_past())
    assert ix.kind == "letters"
    got = ix.suggest("UPI/DR/9/NEW BALAJI MEDICAL S/YESB/q9@ybl/UPI", "out", "NEWBALAJIMEDICALS2")
    assert got and got.cat_id == 5 and got.like == ["New Balaji Medical", "New Balaji Medicals"]
    assert ix.suggest("UPI/DR/9/KRISHNA MOTORS/YESB/q9@ybl/UPI", "out") is None  # same owner, other trade
    assert ix.suggest("NEFT*HSBC*ACME TECH SOLUTIONS", "in") is None  # money in: never by likeness
    one = Index([p for p in _past() if p.key != "NEWBALAJIMEDICALS"])
    assert one.suggest("UPI/DR/9/NEW BALAJI MEDICAL S/YESB/q9@ybl/UPI", "out") is None  # one answer is not enough


def test_embedding_model_compares_meaning(monkeypatch):
    space = {"MEDICAL": [1, 0, 0], "PHARMACY": [0.95, 0.31, 0], "SWEETS": [0, 0, 1], "MOTORS": [0, 1, 0]}

    def vec(text):
        for word, v in space.items():
            if word in text:
                return v
        return [0.3, 0.3, 0.3]

    def call(path, payload=None, timeout=0):
        if path == "/api/tags":
            return {"models": [{"name": "qwen2.5:7b"}, {"name": "nomic-embed-text:latest"}]}
        assert path == "/api/embed" and payload["model"] == "nomic-embed-text:latest"
        return {"embeddings": [vec(t) for t in payload["input"]]}

    monkeypatch.setattr(ai, "_call", call)
    similar._CACHE.clear()
    assert similar.embed_model() == "nomic-embed-text:latest"
    ix = Index(_past(), similar.embed_model())
    assert ix.kind == "embed"
    got = ix.suggest("UPI/DR/9/KRISHNA PHARMACY/YESB/q9@ybl/UPI", "out")
    assert got and got.cat_id == 5  # pharmacy is like the medical stores, not like Krishna Sweets
    assert ix.suggest("UPI/DR/9/KRISHNA MOTORS/YESB/q9@ybl/UPI", "out") is None


def test_answers_leave_out_people_loans_and_upi_payment(env):  # noqa: F811
    c, ids, cats = env

    def row(text, key, kind, txn_type, cat):
        return Transaction(
            account_id=ids["SBI savings"],
            date=date(2026, 8, 7),
            amount_paise=90000,
            direction="out",
            txn_type=txn_type,
            category_id=cats.get(cat) if cat else None,
            raw_narration=text,
            counterparty_key=key,
            counterparty_name=key.title(),
            counterparty_kind=kind,
            tag_source="owner",
            review_status="reviewed",
            import_id=1,
        )

    with session_scope() as s:
        s.add(
            row("UPI/DR/1/APOLLO PHARMACY/YESB/q1@ybl/UPI", "APOLLOPHARMACY", "business", "expense", "Health & Fitness")
        )
        s.add(row("UPI/DR/2/NEHA S/YESB/neha@okicici/UPI", "NEHAS", "person", "expense", "Travel"))
        s.add(row("UPI/DR/3/RAVI/YESB/ravi@okicici/UPI", "RAVI", "unknown", "lent", None))
        s.add(row("UPI/DR/4/SOME SHOP/YESB/q4@ybl/UPI", "SOMESHOP", "business", "expense", "UPI Payment"))
    with session_scope() as s:
        assert [a.key for a in similar.answers(s)] == ["APOLLOPHARMACY"]


def test_run_answers_like_payees_without_asking_the_ai(env, monkeypatch):  # noqa: F811
    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "sep.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000061/NEW BALAJI MEDICAL/YESB/q712345678@ybl/UPI", 640.0, 0),
                ("02/09/2026", "UPI/DR/600000000062/BALAJI MEDICAL STORE/YESB/q712345679@ybl/UPI", 720.0, 0),
                ("02/09/2026", "UPI/DR/600000000064/NEW BALAJI MEDICALS/YESB/q712345671@ybl/UPI", 720.0, 0),
                ("03/09/2026", "UPI/DR/600000000063/MYSTERY SHOP/YESB/q712345670@ybl/UPI", 999.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        for key in ("NEWBALAJIMEDICAL", "NEWBALAJIMEDICALS"):
            t = s.scalar(select(Transaction).where(Transaction.counterparty_key == key))
            t.txn_type, t.category_id = "expense", cats["Health & Fitness"]
            t.tag_source, t.review_status = "owner", "reviewed"
    monkeypatch.setattr(similar, "LIMITS", {"embed": (0.85, 0.75, 0.6), "letters": (0.5, 0.4, 0.6)})
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "models": [], "model": "x", "error": ""})
    fake = FakeAI({"MYSTERY": {"type": "expense", "category": "Shopping", "confidence": 0.6}})
    monkeypatch.setattr(ai, "classify", fake)
    engine.run_job()
    asked = [it["text"] for batch in fake.calls for it in batch]
    assert any("MYSTERY" in t for t in asked) and not any("BALAJI" in t for t in asked)
    p = next(p for p in engine.PROPOSALS if p["source"] == "similar")
    assert p["cat_id"] == cats["Health & Fitness"] and p["why"].startswith("Like your answers for New Balaji")
    assert engine.STATUS["similar"] == 1
    engine.save(ticked={p["gid"]})
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "BALAJIMEDICALSTORE"))
        assert t.category_id == cats["Health & Fitness"] and t.note.startswith("Like your past answers")


def test_embedding_download_keeps_the_sorting_model(env, monkeypatch):  # noqa: F811
    c, ids, cats = env
    calls = []
    monkeypatch.setattr(local_ai, "start_pull", lambda name, chat=True: calls.append((name, chat)) or True)
    c.post("/ai/pull", data={"model": "nomic-embed-text", "next": "/ai"})
    assert calls == [("nomic-embed-text", False)]
