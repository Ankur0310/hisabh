"""M3: a series card in the Inbox; one answer sorts the series, and the rule sorts next month's line."""

from sqlalchemy import select
from tests.test_m4_learning import env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import DecisionRow, RecurringItem, Transaction
from pfos.db.session import session_scope
from pfos.parakh import l5_recurring

RENT = [
    ("05/06/2026", 18000.0),
    ("03/07/2026", 18000.0),
    ("05/08/2026", 18000.0),
    ("04/09/2026", 18000.0),
    ("06/10/2026", 18000.0),
]


def _lines(rows, start=1):
    return [
        (d, f"UPI/DR/6000000002{i:02d}/RAMESH NAIR/ICIC/9876500000@okicici/UPI", amt, 0)
        for i, (d, amt) in enumerate(rows, start)
    ]


def test_series_card_answer_and_rule(env):  # noqa: F811
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    one_off = [("17/08/2026", "UPI/DR/600000000299/RAMESH NAIR/ICIC/9876500000@okicici/UPI", 500.0, 0)]
    imp(
        c, "initial", ids["SBI savings"], "a.csv", statement(sorted(_lines(RENT) + one_off, key=lambda r: r[0][3:5]))[0]
    )

    page = c.get("/inbox").text
    assert "Payments that repeat" in page
    with session_scope() as s:
        [sr] = [x for x in l5_recurring.cards(s) if x.key == "RAMESHNAIR"]
        sid = l5_recurring.series_id_of(sr)
        assert sr.count == 5 and sr.suggests[0] == "housing.rent"
    import re

    rid = re.search(r'href="/inbox\?q=(r[0-9a-f]+)"', page).group(1)
    q = c.get(f"/inbox?q={rid}").text
    assert "around the 5th of each month, 5 times" in q or "₹18,000 to Ramesh Nair" in q

    r = c.post("/inbox/series", data={"sid": sid, "choice": "housing.rent", "remember": "1"})
    assert r.status_code in (200, 303)
    with session_scope() as s:
        rows = s.scalars(select(Transaction).where(Transaction.counterparty_key == "RAMESHNAIR")).all()
        rent = [t for t in rows if t.amount_paise == 1800000]
        small = [t for t in rows if t.amount_paise == 50000]
        assert {t.category_id for t in rent} == {cats["Rent & Housing"]}
        assert all(t.series_id and t.review_status == "reviewed" for t in rent)
        assert small[0].category_id != cats["Rent & Housing"] and small[0].series_id is None  # still asked
        item = s.scalar(select(RecurringItem).where(RecurringItem.source == "inbox"))
        assert (item.amount_paise, item.frequency, item.tolerance_pct) == (1800000, "monthly", 20)
        d = s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == rent[0].id)).all()[-1]
        assert (d.layer, d.saved, d.key) == ("L8", "owner", "housing.rent")

    # next month: the series rule (L1) sorts the new rent line; a different amount is not touched
    imp(c, "monthly", ids["SBI savings"], "b.csv",
        statement(_lines([("05/11/2026", 18500.0), ("20/11/2026", 2000.0)], 40))[0])  # fmt: skip
    with session_scope() as s:
        new = {t.amount_paise: t for t in s.scalars(select(Transaction).where(Transaction.date >= "2026-11-01"))}
        assert new[1850000].category_id == cats["Rent & Housing"] and new[1850000].series_id == item.id
        assert new[200000].category_id != cats["Rent & Housing"]
        d = s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == new[1850000].id)).all()[-1]
        assert (d.layer, d.source_ref, d.key) == ("L1", f"series:{item.id}", "housing.rent")
        assert not [x for x in l5_recurring.cards(s) if x.key == "RAMESHNAIR" and x.usual_paise == 1800000]


def test_skip_a_series(env):  # noqa: F811
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    imp(c, "initial", ids["SBI savings"], "a.csv", statement(_lines(RENT))[0])

    with session_scope() as s:
        [sr] = l5_recurring.cards(s)
    c.post("/inbox/series", data={"sid": l5_recurring.series_id_of(sr), "answer": "skip"})
    with session_scope() as s:
        assert l5_recurring.cards(s) == []


def test_one_card_per_person_both_ways(env):  # noqa: F811
    import re

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = [
        ("02/09/2026", "UPI/DR/600000000301/MEERA IYER/ICIC/9876511111@okicici/UPI", 4000.0, 0),
        ("19/09/2026", "UPI/DR/600000000302/MEERA IYER/ICIC/9876511111@okicici/UPI", 6500.0, 0),
        ("25/09/2026", "UPI/CR/600000000303/MEERA IYER/ICIC/9876511111@okicici/UPI", 0, 2500.0),
    ]
    imp(c, "initial", ids["SBI savings"], "p.csv", statement(rows)[0])
    page = c.get("/inbox").text
    assert "Money with people" in page
    mid = re.search(r'href="/inbox\?q=(m[0-9a-f]+)"', page).group(1)
    card = c.get(f"/inbox?q={mid}").text
    assert "Who is this to you?" in card and "you paid ₹10,500" in card and "you received ₹2,500" in card
    with session_scope() as s:
        line_ids = [t.id for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == "MEERAIYER"))]
    c.post("/inbox/person", data={"key": "MEERAIYER", "ids": ",".join(map(str, line_ids)), "choice": "family",
                                  "remember": "1"})  # fmt: skip
    with session_scope() as s:
        got = {
            t.direction: t for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == "MEERAIYER"))
        }
        assert got["out"].category_id == cats["Family support"] and got["in"].txn_type == "income"
        d = s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == got["out"].id)).all()[-1]
        assert (d.layer, d.key) == ("L8", "people.family_support")


def test_only_this_line_makes_no_rule(env):  # noqa: F811
    from pfos.db.models import Rule

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = [
        ("02/09/2026", "UPI/DR/600000000401/GUPTA KIRANA/YESB/q711111111@ybl/UPI", 640.0, 0),
        ("03/09/2026", "UPI/DR/600000000402/GUPTA KIRANA/YESB/q711111111@ybl/UPI", 380.0, 0),
    ]
    imp(c, "initial", ids["SBI savings"], "k.csv", statement(rows)[0])
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.amount_paise == 64000))
        tid, other = t.id, s.scalar(select(Transaction).where(Transaction.amount_paise == 38000)).id
    page = c.get(f"/transactions/{tid}/edit").text
    assert "Only this line" in page
    c.post(f"/transactions/{tid}/edit", data={"txn_type": "expense", "date": "2026-09-02", "amount": "640",
           "account_id": str(ids["SBI savings"]), "category_expense": str(cats["Groceries & Quick Commerce"]),
           "description": "", "note": "", "next": "/transactions", "scope": "line"})  # fmt: skip
    with session_scope() as s:
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "GUPTAKIRANA")) is None
        assert s.get(Transaction, other).category_id != cats["Groceries & Quick Commerce"]


def test_coming_up_on_money(env):  # noqa: F811
    from datetime import date

    from pfos.services.recurring import upcoming

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    imp(c, "initial", ids["SBI savings"], "a.csv", statement(_lines(RENT))[0])
    with session_scope() as s:
        s.add(RecurringItem(name="Ramesh Nair", counterparty_key="RAMESHNAIR", direction="out",
                            account_id=ids["SBI savings"], txn_type="expense", category_id=cats["Rent & Housing"],
                            amount_paise=1800000, tolerance_pct=20, frequency="monthly", day=5, source="inbox"))  # fmt: skip
    with session_scope() as s:
        due = upcoming(s, today=date(2026, 11, 1))
        assert [(x["date"], x["state"]) for x in due] == [(date(2026, 11, 5), "due")]  # no statement for Nov yet
        seen = upcoming(s, today=date(2026, 10, 2))
        assert all(x["date"] != date(2026, 10, 5) for x in seen)  # October's rent was paid on the 6th
    assert c.get("/money").status_code == 200


def test_links_open_the_right_question(env):  # noqa: F811
    import re

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = _lines(RENT) + [("20/09/2026", "UPI/DR/600000000601/MEERA IYER/ICIC/9876511111@okicici/UPI", 4000.0, 0)]
    imp(c, "initial", ids["SBI savings"], "q.csv", statement(sorted(rows, key=lambda r: r[0][3:5] + r[0][:2]))[0])
    with session_scope() as s:
        meera = s.scalar(select(Transaction).where(Transaction.counterparty_key == "MEERAIYER")).id
        rent = s.scalars(select(Transaction).where(Transaction.counterparty_key == "RAMESHNAIR")).first().id
    page = c.get(f"/inbox?t={meera}").text
    assert re.search(r'aria-current="true">\s*<span[^>]*><span[^>]*>Meera Iyer', page)
    page = c.get(f"/inbox?t={rent}").text
    assert "A payment that repeats" in page
    page = c.get("/inbox?t=999999").text
    assert "already answered" in page


def test_kept_lists_refresh_after_an_answer(env):  # noqa: F811
    """The Inbox and People lists are kept between pages, and rebuilt as soon as anything is saved."""
    import re

    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    rows = [("20/09/2026", "UPI/DR/600000000701/KAVYA RAO/ICIC/9876544444@okicici/UPI", 4000.0, 0)]
    imp(c, "initial", ids["SBI savings"], "k.csv", statement(rows)[0])
    first = c.get("/inbox").text
    assert "Kavya Rao" in first and c.get("/inbox").text.count("Kavya Rao") == first.count("Kavya Rao")
    with session_scope() as s:
        tid = s.scalar(select(Transaction).where(Transaction.counterparty_key == "KAVYARAO")).id
    c.post("/inbox/person", data={"key": "KAVYARAO", "ids": str(tid), "choice": "family", "remember": "1"})
    after = c.get("/inbox").text
    assert not re.search(r'href="/inbox\?q=m[0-9a-f]+"[^>]*>\s*<span[^>]*><span[^>]*>Kavya Rao', after)
    with session_scope() as s:  # a change made outside any page is seen too
        t = s.get(Transaction, tid)
        t.txn_type, t.category_id, t.review_status, t.tag_source = "unclassified", None, "needs_review", "none"
    assert "Kavya Rao" in c.get("/inbox").text
