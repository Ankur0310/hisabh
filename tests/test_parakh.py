"""Parakh M1: every answer carries a key and a layer, and the layers run in order."""

from datetime import date

import pytest
from sqlalchemy import select
from tests.test_m4_learning import env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import Category, Rule, Transaction
from pfos.db.session import session_scope
from pfos.parakh import engine, l0_clean, taxonomy
from pfos.parakh.decision import band
from pfos.parakh.rule_keys import MERCHANT_KEYS, RULE_KEYS
from pfos.tagging import learned
from pfos.tagging.builtin_rules import CARD_RULES, RULES, classify
from pfos.tagging.merchant_list import MERCHANTS


def _fits(key: str, txn_type: str, category: str | None) -> bool:
    k = taxonomy.get(key)
    same_type = k.txn_type == txn_type or (txn_type == "refund" and k.txn_type == "expense")
    return same_type and k.category == category


@pytest.mark.parametrize("rule", RULES + CARD_RULES, ids=lambda r: r.name)
def test_every_builtin_rule_has_a_matching_key(rule):
    assert _fits(RULE_KEYS[rule.name], rule.txn_type, rule.category)


def test_every_merchant_has_a_matching_key():
    for name, _names, _handles, txn_type, category in MERCHANTS:
        assert _fits(MERCHANT_KEYS[name], txn_type, category), name


def test_key_for_old_answers():
    assert taxonomy.key_for("expense", "Food Delivery") == "food.delivery"
    assert taxonomy.key_for("expense", "Health & Fitness") == "health.other"
    assert taxonomy.key_for("refund", "Food Delivery") == "food.delivery"
    assert taxonomy.key_for("expense", "Drinks") == "other.other"  # the owner's own category
    assert taxonomy.key_for("lent", None) == "people.lent"
    assert taxonomy.key_for("unclassified", None) == ""


def test_bands_follow_plaid():
    assert (band(0.99), band(0.95), band(0.7), band(0.2)) == ("very_high", "high", "medium", "low")


@pytest.mark.parametrize(
    "text,direction,amount,layer,key",
    [
        ("NEFT CR-HDFC0000240-ACME SOFTWARE PVT LTD-SALARY NOV", "in", 16500000, "L2", "income.salary"),
        ("UPI/DR/1/CRED CLUB/AXIS/cred.club@axisbank/card bill", "out", 1955900, "L2", "transfer.card_bill"),
        ("UPI/DR/1/SWIGGY/ICIC/swiggy.stores@icici/Pay", "out", 48600, "L3", "food.delivery"),
        ("UPI/DR/1/LENSKART/YESB/lenskart@ybl/UPI", "out", 240000, "L3", "health.eye"),
        ("UPI/DR/1/RAMESH NAIR/ICIC/ramesh44@okicici/UPI", "out", 600000, "L8", "other.upi_unknown"),
        ("SOMETHING ODD", "in", 100, "L8", ""),
    ],
)
def test_builtin_layers(text, direction, amount, layer, key):
    d = classify(text, direction, amount)
    assert (d.layer, d.key) == (layer, key), d


def test_gateway_is_split_off():
    line = l0_clean.clean("POS 4521XXXX1234 RAZORPAY*LENSKART BANGALORE", "out", 240000, "credit_card")
    assert (line.gateway, line.merchant_text, line.channel) == ("RAZORPAY", "LENSKART BANGALORE", "card")
    d = engine.decide(line.text, "out", 240000, account_kind="credit_card")
    assert (d.layer, d.key, d.why) == ("L3", "health.eye", "Known merchant: Lenskart (via Razorpay)")
    assert l0_clean.split_gateway("UPI/DR/1/RAMESH/YESB/ramesh@ybl/UPI") == ("", "")


def test_my_rules_win_and_near_names_are_l4(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        for key, name in (("SWIGGY", "Swiggy"), ("NEWBALAJIMEDICAL", "New Balaji Medical")):
            s.add(
                Rule(
                    counterparty_key=key,
                    counterparty_name=name,
                    direction="out",
                    account_kind="",
                    txn_type="expense",
                    category_id=cats["Gifts & Donations"],
                )
            )
    with session_scope() as s:
        rmap = learned.rules_map(s)
        by_id = {c.id: c.name for c in s.scalars(select(Category))}
    mine = engine.decide("UPI/DR/1/SWIGGY/ICIC/swiggy.stores@icici/Pay", "out", 48600, rmap=rmap, cats_by_id=by_id)
    assert (mine.layer, mine.key, mine.category) == ("L1", "gifts.other", "Gifts & Donations")  # beats L3
    near = engine.decide(
        "UPI/DR/1/NEW BALAJI MEDICALS/YESB/q712345678@ybl/UPI", "out", 64000, rmap=rmap, cats_by_id=by_id
    )
    assert near.layer == "L4" and near.why.endswith("(similar name)")


def test_missing_default_categories_are_added_once(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        s.delete(s.get(Category, cats["Taxes"]))
    settings_store.set("categories_v2", "")
    with session_scope() as s:
        assert learned.maintenance(s).get("categories_v2") == 1
        assert s.scalar(select(Category).where(Category.name == "Taxes", Category.parent_id.is_(None)))
    with session_scope() as s:
        assert learned.add_missing_categories(s) == 0


def test_import_keeps_the_same_answers(env):  # noqa: F811
    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "a.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000071/SWIGGY/ICIC/swiggy.stores@icici/Pay", 486.0, 0),
                ("02/09/2026", "UPI/DR/600000000072/LENSKART/YESB/lenskart@ybl/UPI", 2400.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        rows = {
            t.counterparty_key: t for t in s.scalars(select(Transaction).where(Transaction.date >= date(2026, 9, 1)))
        }
        assert rows["SWIGGY"].category_id == cats["Food Delivery"]
        assert rows["LENSKART"].category_id == cats["Health & Fitness"]


def _decisions(s, key):
    from pfos.db.models import DecisionRow

    t = s.scalar(select(Transaction).where(Transaction.counterparty_key == key))
    rows = s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == t.id).order_by(DecisionRow.id)).all()
    return t, [(r.layer, r.key, r.saved) for r in rows]


def test_every_imported_line_gets_a_decision_and_answers_add_more(env):  # noqa: F811
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "b.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000081/SWIGGY/ICIC/swiggy.stores@icici/Pay", 486.0, 0),
                ("02/09/2026", "UPI/DR/600000000082/GUPTA KIRANA/YESB/q712345678@ybl/UPI", 640.0, 0),
                ("03/09/2026", "UPI/DR/600000000083/GUPTA KIRANA/YESB/q712345678@ybl/UPI", 380.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        assert _decisions(s, "SWIGGY")[1] == [("L3", "food.delivery", "auto")]
        t, rows = _decisions(s, "GUPTAKIRANA")
        assert rows == [("L8", "other.upi_unknown", "parked")]
        tid = t.id
    # the owner answers one line: L8 owner on it, L1 rule on the other one
    r = c.post(
        f"/transactions/{tid}/edit",
        data={
            "txn_type": "expense",
            "date": "2026-09-02",
            "amount": "640",
            "account_id": str(ids["SBI savings"]),
            "category_expense": str(cats["Groceries & Quick Commerce"]),
            "description": "",
            "note": "",
            "next": "/transactions",
        },
    )
    assert r.status_code in (200, 303)
    with session_scope() as s:
        from pfos.db.models import DecisionRow

        both = s.scalars(select(Transaction).where(Transaction.counterparty_key == "GUPTAKIRANA")).all()
        layers = sorted(
            (d.layer, d.key, d.saved)
            for t in both
            for d in s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == t.id))
            if d.saved != "parked"
        )
        assert layers == [("L1", "groceries.other", "auto"), ("L8", "groceries.other", "owner")]
    with session_scope() as s:
        tid = next(
            t.id
            for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == "GUPTAKIRANA"))
            if t.tag_source == "owner"
        )
    page = c.get(f"/transactions/{tid}/edit").text
    assert "How this line was sorted" in page and "your answer" in page and "parked for you" in page


def test_deleting_a_line_deletes_its_decisions(env):  # noqa: F811
    from pfos.db.models import DecisionRow

    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "c.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000091/SWIGGY/ICIC/swiggy.stores@icici/Pay", 486.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "SWIGGY"))
        s.delete(t)
    with session_scope() as s:
        assert not s.scalars(select(DecisionRow)).all()


@pytest.mark.parametrize(
    "text,direction,key",
    [
        ("ATM WDL CHG 3 FREE TXN EXCEEDED", "out", "fee.atm"),
        ("NACH RTN CHG ACME FINANCE", "out", "fee.bounce"),
        ("IGST ON SMS CHARGES", "out", "fee.gst"),
        ("AMB CHARGES FOR SEP", "out", "fee.bank_charges"),
        ("CHQ BOOK ISSUE CHARGES", "out", "fee.bank_charges"),
        ("LOCKER RENT 2026", "out", "fee.bank_charges"),
        ("INT.CR FOR QTR ENDED SEP", "in", "income.interest"),
        ("INTEREST PAID TILL 30-09-2026", "in", "income.interest"),
        ("FD INT 3301234 TDS NIL", "in", "income.interest"),
    ],
)
def test_bank_wording_is_a_hard_fact(text, direction, key):
    d = classify(text, direction, 10000)
    assert (d.layer, d.key) == ("L2", key), d


def test_bounce_the_bike_rental_is_not_a_bounce_charge():
    assert classify("UPI/DR/1/BOUNCE/YESB/bounce@ybl/UPI", "out", 30000).key != "fee.bounce"


def test_layer_report_counts_what_the_owner_changed(env):  # noqa: F811
    from pfos.parakh.record import layer_report

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "r.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000091/SWIGGY/ICIC/swiggy.stores@icici/Pay", 300.0, 0),
                ("02/09/2026", "UPI/DR/600000000092/ZOMATO/YESB/zomato@ybl/UPI", 200.0, 0),
                ("03/09/2026", "UPI/DR/600000000093/SHARMA STORE/YESB/q799999999@ybl/UPI", 150.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        z = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ZOMATO"))
        zid, zdate = z.id, z.date
    c.post(
        f"/transactions/{zid}/edit",
        data={
            "txn_type": "expense",
            "date": zdate.isoformat(),
            "amount": "200",
            "account_id": str(ids["SBI savings"]),
            "category_expense": str(cats["Groceries & Quick Commerce"]),
            "description": "",
            "note": "",
            "next": "/transactions",
        },
    )
    with session_scope() as s:
        rep = {r["layer"]: r for r in layer_report(s)}
    assert rep["L3"]["lines"] == 2 and rep["L3"]["same"] == 1 and rep["L3"]["changed"] == 1
    assert rep["L3"]["checked"] == 1
    assert rep["L8"]["parked"] == 1 and rep["L8"]["checked"] == 0
