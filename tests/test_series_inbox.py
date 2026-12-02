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
    q = c.get("/inbox").text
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
        assert (d.layer, d.source_ref) == ("L1", f"series:{item.id}")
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
