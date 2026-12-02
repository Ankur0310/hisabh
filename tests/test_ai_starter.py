"""The local AI starts with a layer of common Indian examples, after the owner's own decisions."""

import json

from tests.test_local_ai import ollama, tags  # noqa: F401

from pfos.tagging import ai, starter


def test_examples_use_only_categories_the_owner_has():
    every = {c for *_, c in starter.EXAMPLES if c}
    assert len(starter.examples(every)) == len(starter.EXAMPLES)
    fewer = starter.examples(every - {"Food & Dining › Food Delivery"})
    assert all(e["category"] != "Food & Dining › Food Delivery" for e in fewer)
    assert any(e["type"] == "transfer" and e["category"] is None for e in fewer)  # no category needed


def test_prompt_lists_owner_decisions_first_then_common_ones(logged_in):
    own = {
        "text": "UPI/DR/1/CORNER BAKERY",
        "dir": "out",
        "amount": 80,
        "type": "expense",
        "category": "Groceries & Quick Commerce",
    }
    common = starter.examples({"Food & Dining › Food Delivery"})[:1]
    p = ai.build_prompt([], [("food.delivery", "Food delivery", "Swiggy, Zomato")], [own, *common])
    i_own, i_common = p.index("own decisions"), p.index("common Indian merchants")
    assert i_own < i_common and "CORNER BAKERY" in p[i_own:i_common] and "SWIGGY" in p[i_common:]
    assert '"common"' not in p  # the marker is not shown to the model
    assert "common Indian merchants" not in ai.build_prompt([], [], [own])


def test_a_new_install_runs_with_the_common_layer(logged_in, monkeypatch):
    from datetime import date

    from pfos.db.models import Account, Transaction
    from pfos.db.session import session_scope
    from pfos.tagging import engine

    with session_scope() as s:
        a = Account(name="Test savings", kind="bank", source_parser="generic_bank", opening_date=date(2026, 1, 1))
        s.add(a)
        s.flush()
        s.add(
            Transaction(
                account_id=a.id,
                date=date(2026, 11, 3),
                amount_paise=450_00,
                direction="out",
                txn_type="unclassified",
                raw_narration="UPI/DR/699/EATSURE SWIGGY/ICIC/eatsure@icici",
                tag_source="builtin_rule",
                note="Rule: No rule matched",
                review_status="needs_review",
            )
        )
    seen = {}

    def fake(items, keys, examples=None):
        seen["examples"] = examples or []
        return []

    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    monkeypatch.setattr(ai, "classify", fake)
    engine.run_job()
    assert seen["examples"] and all(e.get("common") for e in seen["examples"])  # nobody taught it yet
    assert "SWIGGY" in json.dumps(seen["examples"][0])  # the most similar comes first


def test_local_ai_page_says_what_it_starts_with(logged_in, ollama):  # noqa: F811
    ollama["tags"] = tags(("qwen2.5:7b", 4.7e9, "qwen2"))
    page = logged_in.get("/ai").text
    assert "It doesn&#39;t start from zero" in page or "It doesn't start from zero" in page
    assert f"{len(starter.EXAMPLES)}</span> worked examples" in page
