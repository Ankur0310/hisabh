"""M5: L6 compares with the merchant database and keeps its vectors; L7 answers with keys, two choices and a
reason, gets the nearest shop type as a hint, and is never asked about money coming in."""

from sqlalchemy import select
from tests.test_local_ai import ollama, tags  # noqa: F401
from tests.test_m4_learning import env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import EmbeddingRow
from pfos.db.session import session_scope
from pfos.tagging import ai, engine, similar
from webcheck import questions


def test_l6_knows_the_merchant_database(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        shops = similar.merchant_answers(s)
    assert len(shops) > 300 and all(a.source == "merchant" and a.direction == "out" for a in shops)
    medplus = next(a for a in shops if a.name == "Medplus")
    assert medplus.cat_id == cats["Health & Fitness"] and "PHARMACY" in similar.clean(medplus.text)
    ix = similar.Index(shops)  # letters only
    assert ix.hint("POS 4521 MEDPLUS PHARMACY KORAMANGALA") == "pharmacy"
    assert ix.hint("UPI/DR/1/XQZW/YESB/q9@ybl/UPI") == ""


def test_why_names_your_answers_and_known_shops():
    s = similar.Suggestion("expense", 5, 0.9, True, ["New Balaji Medical"], ["Medplus", "Apollo"])
    assert s.why == "Like your answer for New Balaji Medical, and known shops: Medplus, Apollo"
    assert similar.Suggestion("expense", 5, 0.9, True, [], ["Medplus"]).why == "Like known shop: Medplus"


def test_vectors_are_kept_between_runs(env, monkeypatch):  # noqa: F811
    calls = []

    def call(path, payload=None, timeout=0):
        calls.append(len(payload["input"]))
        return {"embeddings": [[1.0, 0.0, float(len(t))] for t in payload["input"]]}

    monkeypatch.setattr(ai, "_call", call)
    similar._CACHE.clear()
    first = similar._embed("nomic-embed-text:latest", ["KRISHNA PHARMACY", "SRI SAI TEA STALL"])
    similar._CACHE.clear()  # as after a restart
    again = similar._embed("nomic-embed-text:latest", ["KRISHNA PHARMACY", "SRI SAI TEA STALL", "NEW SHOP"])
    assert calls == [2, 1]  # only the new text is worked out
    assert [round(x, 4) for x in again[0]] == [round(x, 4) for x in first[0]]
    with session_scope() as s:
        assert len(s.scalars(select(EmbeddingRow)).all()) == 3


def test_choices_read_keys_best_first():
    keymap = {"health.pharmacy": ("expense", 5), "health.other": ("expense", 5), "shopping.other": ("expense", 7)}
    res = {"keys": [{"key": "health.pharmacy", "confidence": 0.7}, {"key": "health.other", "confidence": 0.2},
                    {"key": "made.up", "confidence": 0.9}, {"key": "shopping.other", "confidence": 0.1}]}  # fmt: skip
    got = engine._choices(res, keymap, "out", {})
    assert got == [("expense", 5, 0.7, "health.pharmacy"), ("expense", 7, 0.1, "shopping.other")]  # same category once
    assert engine._choices({"keys": [{"key": "made.up"}]}, keymap, "out", {}) == []


def test_ai_menu_is_spending_keys_only(env):  # noqa: F811
    with session_scope() as s:
        menu, keymap = engine.ai_keys(s)
    keys = {k for k, _l, _a in menu}
    assert "health.pharmacy" in keys and "invest.mutual_fund" in keys
    assert not keys & {"people.lent", "income.salary", "transfer.own_account", "other.upi_unknown"}
    assert keymap["food.delivery"][0] == "expense" and keymap["food.delivery"][1]


def test_ai_gets_hints_answers_two_ways_and_never_sees_money_in(env, ollama, monkeypatch):  # noqa: F811
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = [
        ("02/09/2026", "UPI/DR/600000000501/SHREE GANESH MEDICOS/YESB/q712340000@ybl/UPI", 412.0, 0),
        ("05/09/2026", "UPI/CR/600000000502/SOMECORP SERVICES/HDFC/somecorp@hdfcbank/UPI", 0, 9000.0),
    ]
    imp(c, "initial", ids["SBI savings"], "m5.csv", statement(rows)[0])
    asked = []

    def fake(items, keys, examples=None):
        asked.extend(items)
        assert all(isinstance(k, tuple) and len(k) == 3 for k in keys)
        return [{"id": it["id"], "keys": [{"key": "health.pharmacy", "confidence": 0.62},
                                          {"key": "shopping.other", "confidence": 0.2}],
                 "reason": "medicos in the shop name means a chemist, a pharmacy shop"} for it in items]  # fmt: skip

    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    monkeypatch.setattr(ai, "classify", fake)
    monkeypatch.setattr(similar, "embed_model", lambda: "")
    engine.run_job()
    assert [("MEDICOS" in it["text"]) for it in asked] == [True]  # money in is left for you
    assert "dir" not in asked[0] and engine.STATUS["money_in"] == 1
    p = engine.PROPOSALS[0]
    assert p["cat_id"] == cats["Health & Fitness"] and p["key"] == "health.pharmacy"
    assert p["alt_value"] == f"expense|{cats['Shopping']}" and p["alt_label"] == "Shopping"
    assert p["reason"] == "medicos in the shop name means a chemist, a pharmacy shop"
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    prop = c.get("/api/v1/ai").json()["proposals"][0]
    assert "Shopping (its second choice)" in [o["label"] for o in prop["groups"][0]["options"]]
    assert "medicos in the shop name" in prop["reason"]
    engine.discard()


def test_the_payment_note_reaches_the_ai_and_the_inbox(env, monkeypatch):  # noqa: F811
    from pfos.tagging.counterparty import upi_note

    assert upi_note("UPI/DR/626468017048/SOME SHOP IN/UTIB/someshopint/Book") == "Book"
    assert upi_note("UPI/DR/1/X/YESB/q1@ybl/UPI") == "" and upi_note("UPI/CR/1/X/SBIN/9876/Sent") == ""
    assert "cut it short" in ai.build_prompt([], []) or "cut short" in ai.build_prompt([], [])
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = [("21/09/2026", "UPI/DR/600000000801/SOME SHOP IN/UTIB/someshopint/Book", 7373.0, 0)]
    imp(c, "initial", ids["SBI savings"], "b.csv", statement(rows)[0])
    asked = []
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    monkeypatch.setattr(ai, "classify", lambda items, keys, examples=None: asked.extend(items) or [])
    monkeypatch.setattr(similar, "embed_model", lambda: "")
    engine.run_job()
    assert asked and asked[0].get("note") == "Book"
    assert [q["paymentNote"] for q in questions(c, "category")] == ["Book"]
