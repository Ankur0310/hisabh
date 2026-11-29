"""Fuzzy payee aliases: a shop printed a little differently gets your rule; people never do."""

from sqlalchemy import select
from tests.test_m4_learning import env, imp, statement  # noqa: F401

from pfos.db.models import Rule, Transaction
from pfos.db.session import session_scope
from pfos.tagging import learned


def _rule(s, key, name, direction, txn_type, cat):
    r = Rule(
        counterparty_key=key,
        counterparty_name=name,
        direction=direction,
        account_kind="",
        txn_type=txn_type,
        category_id=cat,
    )
    s.add(r)
    s.flush()
    return r


def test_close_names_match_for_shops_only():
    assert learned.similar_key("NEWBALAJIMEDICAL", "NEWBALAJIMEDICALS")
    assert learned.similar_key("APOLLOPHARMACY", "APOLLOPHARMACYLTD")
    assert not learned.similar_key("SHARMAGENERALSTORE", "VERMAGENERALSTORE")
    assert not learned.similar_key("AMAZON", "AMAZONPAY")
    assert not learned.similar_key("KRISHNA", "KRISHNAA")  # too short to compare


def test_import_uses_your_rule_for_a_near_identical_shop(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        _rule(s, "NEWBALAJIMEDICAL", "New Balaji Medical", "out", "expense", cats["Health & Fitness"])
        _rule(s, "RAMESHKUMAR", "Ramesh Kumar", "out", "expense", cats["Travel"])
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "sep.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000041/NEW BALAJI MEDICALS/YESB/q712345678@ybl/UPI", 640.0, 0),
                ("02/09/2026", "UPI/DR/600000000042/RAMESH KUMARI/SBIN/rk1990@oksbi/UPI", 900.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        shop = s.scalar(select(Transaction).where(Transaction.counterparty_key == "NEWBALAJIMEDICALS"))
        assert shop.category_id == cats["Health & Fitness"] and shop.tag_source == "learned_rule"
        assert "similar name" in shop.note
        person = s.scalar(select(Transaction).where(Transaction.counterparty_key == "RAMESHKUMARI"))
        assert person.category_id != cats["Travel"]  # a different person, not a typo


def test_a_new_rule_also_sorts_undecided_rows_of_a_near_identical_shop(env):  # noqa: F811
    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "sep.csv",
        statement(
            [
                ("01/09/2026", "UPI/DR/600000000051/SRI SAI TEA STALL/YESB/q712345678@ybl/UPI", 640.0, 0),
                ("02/09/2026", "UPI/DR/600000000052/SRI SAI TEA STAL/YESB/q712345679@ybl/UPI", 720.0, 0),
                ("03/09/2026", "UPI/DR/600000000053/SRI SAI TEA STAL/YESB/q712345679@ybl/UPI", 700.0, 0),
            ]
        )[0],
    )
    with session_scope() as s:
        first = s.scalar(select(Transaction).where(Transaction.counterparty_key == "SRISAITEASTALL"))
        stal = list(s.scalars(select(Transaction).where(Transaction.counterparty_key == "SRISAITEASTAL")))
        stal[0].tag_source, stal[0].review_status = "owner", "reviewed"  # one of them the owner already decided
        stal[0].category_id = cats["Travel"]
        first.txn_type, first.category_id, first.tag_source = "expense", cats["Cafés & Snacks"], "owner"
        s.flush()
        assert learned.learn(s, first) == 1
    with session_scope() as s:
        stal = list(s.scalars(select(Transaction).where(Transaction.counterparty_key == "SRISAITEASTAL")))
        got = sorted((t.tag_source, t.category_id) for t in stal)
        assert got == sorted([("owner", cats["Travel"]), ("learned_rule", cats["Cafés & Snacks"])])
