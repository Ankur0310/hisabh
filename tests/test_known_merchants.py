"""The starting layer from the finee dataset: known merchants, shop-or-person, and the one-time upgrade."""

import json
from datetime import date
from pathlib import Path

from sqlalchemy import select
from tests.test_m4_learning import env  # noqa: F401 — fixture

from pfos import config, settings_store
from pfos.db.models import Transaction
from pfos.db.session import session_scope
from pfos.domain.default_categories import DEFAULT_CATEGORIES
from pfos.parakh.merchant_db import BY_KEY, read_entries
from pfos.tagging import learned, starter
from pfos.tagging.builtin_rules import classify
from pfos.tagging.counterparty import extract
from pfos.tagging.merchants import find

CASES = json.loads((Path(__file__).parent / "fixtures/layer_eval.json").read_text())["cases"]
DEFAULTS = {n for _, top, subs in DEFAULT_CATEGORIES for n in [top, *subs]}


def _share(ok: int, total: int) -> float:
    return ok / total if total else 0.0


def test_every_merchant_has_a_default_category():
    for e in read_entries():
        k = BY_KEY[e["category"]]
        assert e["source"] != "finee" or e["handles"], e["name"]
        assert k.txn_type in ("expense", "investment"), e["name"]
        assert k.category is None or k.category in DEFAULTS, (e["name"], k.category)


def test_dataset_lines_are_sorted_right_before_any_ai():
    shops = [c for c in CASES if c["kind"] == "business"]
    right = sum(
        (r := classify(c["text"], c["dir"], int(c["amount"] * 100))).txn_type == c["type"]
        and r.category == c["category"]
        for c in shops
    )
    assert len(shops) > 200
    assert _share(right, len(shops)) >= 0.97


def test_shop_or_person_on_dataset_lines():
    for kind in ("business", "person"):
        lines = [c for c in CASES if c["kind"] == kind]
        right = sum(extract(c["text"]).kind == kind for c in lines)
        assert _share(right, len(lines)) >= 0.97, kind


def test_people_are_never_given_a_shop_category():
    for c in CASES:
        if c["kind"] == "person":
            r = classify(c["text"], c["dir"], int(c["amount"] * 100))
            assert r.category in ("UPI Payment", "Small daily spends", None), c["text"]


def test_handle_wins_and_longest_name_wins():
    assert find("UPI/DR/1/ANY NAME/YESB/lenskart@ybl/UPI").name == "Lenskart"
    assert find("UPI-SWIGGY-swiggy.stores@icici-ICIC0-1-PAY").name == "Swiggy"
    assert classify("UPI/DR/1/AMAZON PRIME/YESB/amazonprime@apl/UPI", "out", 29900).category == "Subscriptions"
    assert classify("UPI/DR/1/AMAZON/YESB/amazon@apl/UPI", "out", 129900).category == "Online Shopping"
    assert find("UPI/DR/1/VIJAY KUMAR/YESB/vijay12@ybl/UPI") is None  # "VI" only counts as a handle
    assert find("UPI/DR/1/DHAN RAJ/YESB/dhanraj7@okaxis/UPI") is None


def test_money_in_from_a_known_merchant():
    assert classify("UPI/CR/1/ZERODHA/HDFC/zerodha@hdfcbank/UPI", "in", 500000).txn_type == "investment_withdrawal"
    r = classify("UPI/CR/1/LENSKART REFUND/YESB/lenskart@ybl/UPI", "in", 240000)
    assert (r.txn_type, r.category) == ("refund", "Health & Fitness")
    assert classify("UPI/CR/1/LENSKART/YESB/lenskart@ybl/UPI", "in", 240000).rule == "No rule matched"


def test_the_part_before_the_at_decides_shop_or_person():
    assert extract("UPI/DR/1/RAMESH NAIR/ICIC/ramesh44@okicici/UPI").kind == "person"
    assert extract("UPI/DR/1/RAMESH NAIR/YESB/ramesh44@ybl/UPI").kind == "person"
    assert extract("UPI/DR/1/RAJU/YESB/paytmqr2810050501@paytm/UPI").kind == "business"
    assert extract("UPI/DR/1/SHARMA/YESB/q712345678@ybl/UPI").kind == "business"
    assert extract("UPI/DR/1/LEAF N LOV/HDFC/vyapar.17569418/UPI").kind == "business"
    assert extract("UPI/MED PLUS PHARMACY/123/UPI").kind == "business"


def test_local_shop_examples_read_as_shops():
    shops = [t for t, *_ in starter.EXAMPLES if "612300000040" <= t[7:19] <= "612300000059"]
    assert len(shops) == 20
    for t in shops:
        assert extract(t).kind == "business", t


def test_upgrade_retags_default_rows_once_with_a_backup(env):  # noqa: F811
    c, ids, cats = env

    def row(narration, cat, source, note):
        return Transaction(
            account_id=ids["SBI savings"],
            date=date(2026, 8, 7),
            amount_paise=240000,
            direction="out",
            txn_type="expense",
            category_id=cats[cat],
            raw_narration=narration,
            counterparty_key="X",
            counterparty_kind="person",
            tag_source=source,
            review_status="auto_ok",
            note=note,
            import_id=1,
        )

    with session_scope() as s:
        s.add(
            row("UPI/DR/1/LENSKART/YESB/lenskart@ybl/UPI", "UPI Payment", "builtin_rule", "Rule: UPI payment (default)")
        )
        s.add(row("UPI/DR/2/LENSKART/YESB/lenskart@ybl/UPI", "Gifts & Donations", "owner", "Mine"))
    settings_store.set("known_merchants_v1", "")
    before = set((config.DATA_DIR / "backups").glob("*before-known-merchants*"))
    with session_scope() as s:
        res = learned.maintenance(s)
    assert res.get("known_merchants_v1", 0) >= 1
    assert len(set((config.DATA_DIR / "backups").glob("*before-known-merchants*")) - before) == 1
    with session_scope() as s:
        rows = {t.raw_narration[7:8]: t for t in s.scalars(select(Transaction))}
        assert rows["1"].category_id == cats["Health & Fitness"]
        assert rows["1"].counterparty_kind == "business"
        assert rows["2"].category_id == cats["Gifts & Donations"]  # the owner's choice stays


def test_eval_tool_scores_my_rows_without_writing(env, capsys):  # noqa: F811
    import importlib.util

    c, ids, cats = env
    with session_scope() as s:
        for n, (text, cat) in enumerate(
            [
                ("UPI/DR/1/LENSKART/YESB/lenskart@ybl/UPI", "Health & Fitness"),
                ("UPI/DR/2/SOMEONE/YESB/x9@ybl/UPI", "Travel"),
            ]
        ):
            s.add(
                Transaction(
                    account_id=ids["SBI savings"],
                    date=date(2026, 8, 7 + n),
                    amount_paise=240000,
                    direction="out",
                    txn_type="expense",
                    category_id=cats[cat],
                    raw_narration=text,
                    tag_source="owner",
                    review_status="reviewed",
                    import_id=1,
                )
            )
    spec = importlib.util.spec_from_file_location("ai_eval", Path(__file__).parents[1] / "tools/dev/ai_eval.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    before = config.DB_PATH.stat().st_mtime_ns
    tool.mine(use_ai=False, show=False)
    out = capsys.readouterr().out
    assert "Your reviewed rows:            2" in out
    assert "right, of the rest:          1/1 = 100%" in out
    assert "Left for the AI or for you:    1" in out
    assert config.DB_PATH.stat().st_mtime_ns == before


def test_eval_tool_asks_the_ai_once_per_payee(env, capsys, monkeypatch):  # noqa: F811
    import importlib.util

    from pfos.tagging import ai

    c, ids, cats = env
    with session_scope() as s:
        for n in range(3):
            s.add(
                Transaction(
                    account_id=ids["SBI savings"],
                    date=date(2026, 8, 7 + n),
                    amount_paise=90000,
                    direction="out",
                    txn_type="expense",
                    category_id=cats["Restaurants"],
                    raw_narration=f"UPI/DR/{n}/MOONLIGHT DINER/YESB/q55512345{n}@ybl/UPI",
                    counterparty_key="MOONLIGHTDINER",
                    tag_source="owner",
                    review_status="reviewed",
                    import_id=1,
                )
            )
    asked = []

    def fake(items, keys, examples):
        asked.extend(items)
        return [dict(id=i["id"], type="expense", category="Food & Dining › Restaurants", confidence=0.9) for i in items]

    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    monkeypatch.setattr(ai, "classify", fake)
    spec = importlib.util.spec_from_file_location("ai_eval", Path(__file__).parents[1] / "tools/dev/ai_eval.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.mine(use_ai=True, show=False)
    out = capsys.readouterr().out
    assert len(asked) == 1 and asked[0]["count"] == 3
    assert "AI answered 1 of 1 payees" in out and "rows right:                  3/3 = 100%" in out


def test_eval_tool_reports_each_layer(env, capsys):  # noqa: F811
    import importlib.util

    c, ids, cats = env
    with session_scope() as s:
        for n, name in enumerate(["NEW BALAJI MEDICAL", "NEW BALAJI MEDICALS"]):
            s.add(
                Transaction(
                    account_id=ids["SBI savings"],
                    date=date(2026, 8, 7 + n),
                    amount_paise=90000,
                    direction="out",
                    txn_type="expense",
                    category_id=cats["Health & Fitness"],
                    raw_narration=f"UPI/DR/{n}/{name}/YESB/q55512345{n}@ybl/UPI",
                    counterparty_key=name.replace(" ", ""),
                    counterparty_kind="business",
                    tag_source="owner",
                    review_status="reviewed",
                    import_id=1,
                )
            )
    spec = importlib.util.spec_from_file_location("ai_eval", Path(__file__).parents[1] / "tools/dev/ai_eval.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.mine(use_ai=False, show=False)
    out = capsys.readouterr().out
    assert "Near-identical shop names:     2 payees, rows right: 2/2 = 100%" in out
    assert "Like your past answers (letters only" in out
    assert "Left for the AI:               0 payees" in out


def test_shop_words_and_short_brands_need_whole_words():
    from pfos.tagging.counterparty import extract

    def kind(name: str) -> str:
        return extract(f"UPI/DR/1/{name}/HDFC/x/UPI").kind

    # shop words in Indian payee names mean a shop, not a person
    for shop in ["GAME PAL", "SITA BOOKS", "RAJ MOTORS", "NEW STAR OPTICALS", "goindigo", "UBER INDIA", "OLA"]:
        assert kind(shop) == "business", shop
    # short brands must not fire inside a person's name
    for person in ["HUBERT D", "BHOLA NATH", "MILKA SINGH", "RAMESH NAIR"]:
        assert kind(person) == "person", person
