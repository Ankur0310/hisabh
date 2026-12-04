"""Failed payments: money that left and came straight back counts as neither spending nor income."""

from datetime import date

from sqlalchemy import select
from tests.test_m2_import import _upload, csv_statement, setup  # noqa: F401

from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.legacy import v0
from pfos.match import failed
from pfos.views import ledger_view as lv
from webcheck import questions, said, text_of


def _row(s, acct, day, text, amount, direction, tag="builtin_rule", typ="expense"):
    t = Transaction(
        account_id=acct.id,
        date=day,
        amount_paise=amount,
        direction=direction,
        txn_type=typ,
        raw_narration=text,
        description=text,
        tag_source=tag,
        fingerprint=f"{text}{day}{direction}",
    )
    s.add(t)
    return t


def _bank(s):
    a = Account(
        name="Test savings",
        kind="bank",
        source_parser="generic_bank",
        opening_balance_paise=10_000_00,
        opening_date=date(2026, 10, 1),
    )
    s.add(a)
    s.flush()
    return a


def test_pairs_are_found_and_only_sure_unowned_ones_marked_alone(logged_in):
    with session_scope() as s:
        a = _bank(s)
        _row(s, a, date(2026, 11, 3), "UPI/DR/612345678901/SWIGGY/ICIC/upiswiggy", 640_00, "out")
        _row(s, a, date(2026, 11, 4), "UPI/REV/612345678901/SWIGGY", 640_00, "in", typ="unclassified")
        _row(s, a, date(2026, 11, 5), "IMPS TO RAJ KUMAR", 4_000_00, "out")
        _row(s, a, date(2026, 11, 7), "IMPS RET RAJ KUMAR", 4_000_00, "in", typ="unclassified")  # no shared number
        _row(s, a, date(2026, 11, 8), "AMAZON PAY ORDER 123", 999_00, "out")
        _row(s, a, date(2026, 11, 9), "REFUND AMAZON PAY REVERSAL", 999_00, "in", typ="refund")  # a real refund
        _row(s, a, date(2026, 10, 1), "UPI/DR/699999999999/SHOP", 1_000_00, "out")
        _row(s, a, date(2026, 10, 20), "UPI/REV/699999999999/SHOP", 1_000_00, "in")  # 19 days: too far apart
        _row(s, a, date(2026, 11, 12), "UPI/DR/655555555555/CAB", 300_00, "out", tag="manual")
        _row(s, a, date(2026, 11, 12), "UPI/REV/655555555555/CAB", 300_00, "in")  # sure, but the owner tagged one
        s.flush()
        found = {p.out_text.split("/")[2] if "/" in p.out_text else p.out_text: p for p in failed.find(s)}
        assert set(found) == {"612345678901", "IMPS TO RAJ KUMAR", "655555555555"}
        assert found["612345678901"].sure and not found["IMPS TO RAJ KUMAR"].sure
        assert found["655555555555"].owner_tagged
        assert failed.auto_mark(s) == 1
        marked = list(s.scalars(select(Transaction).where(Transaction.txn_type == "failed")))
        assert {t.raw_narration for t in marked} == {
            "UPI/DR/612345678901/SWIGGY/ICIC/upiswiggy",
            "UPI/REV/612345678901/SWIGGY",
        }
        assert {p.out_text for p in failed.questions(s)} == {"IMPS TO RAJ KUMAR", "UPI/DR/655555555555/CAB"}


def test_failed_lines_count_for_nothing_in_the_ledger(logged_in):
    with session_scope() as s:
        a = _bank(s)
        _row(s, a, date(2026, 11, 3), "UPI/DR/612345678901/SWIGGY", 640_00, "out")
        _row(s, a, date(2026, 11, 4), "UPI/REV/612345678901/SWIGGY", 640_00, "in")
        _row(s, a, date(2026, 11, 6), "UPI/DR/600000000002/CHAI", 50_00, "out")
        s.flush()
        failed.auto_mark(s)
        v0.convert(s)
        m = lv.month(s, date(2026, 11, 1), date(2026, 11, 30))
        assert m.spent_paise == 50_00 and m.income_paise == 0
        assert all(p.ok for p in v0.parity(s))  # the balance is the statement's
    lines = logged_in.get("/api/v1/money/accounts/Assets:Bank:Test savings/lines").text
    assert lines.count("Failed payment, money came back") == 2


def test_inbox_asks_and_remembers(logged_in):
    with session_scope() as s:
        a = _bank(s)
        o = _row(s, a, date(2026, 11, 5), "IMPS TO RAJ KUMAR", 4_000_00, "out")
        i = _row(s, a, date(2026, 11, 7), "IMPS RET RAJ KUMAR", 4_000_00, "in")
        o2 = _row(s, a, date(2026, 11, 15), "NEFT TO LANDLORD", 20_000_00, "out")
        i2 = _row(s, a, date(2026, 11, 16), "NEFT RETURN LANDLORD", 20_000_00, "in")
        s.flush()
        ids = (o.id, i.id, o2.id, i2.id)
        v0.convert(s)
    asked = [q for q in questions(logged_in) if "Did the payment fail?" in text_of(q)]
    assert len(asked) == 2 and asked[0]["group"] == "Payments that failed and came back"
    r = logged_in.post("/failed/answer", data={"out_id": ids[0], "in_id": ids[1], "answer": "yes", "next": "/inbox"})
    assert "Marked as a failed payment" in said(r)
    r = logged_in.post("/failed/answer", data={"out_id": ids[2], "in_id": ids[3], "answer": "no", "next": "/inbox"})
    assert "Kept as two real payments" in said(r)
    assert not [q for q in questions(logged_in) if "Did the payment fail?" in text_of(q)]
    with session_scope() as s:
        assert s.get(Transaction, ids[0]).txn_type == "failed" and s.get(Transaction, ids[2]).txn_type != "failed"
        assert failed.questions(s) == []


def test_import_sets_sure_pairs_aside(setup):  # noqa: F811
    c, ids = setup
    rows = [
        ("01/09/2026", "UPI/DR/600000000001/SWIGGY/ICIC/upiswiggy/UPI", 250.0, 0),
        ("02/09/2026", "UPI/REV/600000000001/SWIGGY/ICIC/upiswiggy", 0, 250.0),
        ("10/09/2026", "NEFT*HSBC0400002*HSBCN2749*ACME TECH", 0, 100000.0),
    ]
    bid = _upload(c, "initial", ids["SBI savings"], "sep.csv", csv_statement(rows, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    r = c.post(f"/import/batch/{bid}/commit")
    assert "Set aside 1 failed payment" in said(r)
    with session_scope() as s:
        assert len(list(s.scalars(select(Transaction).where(Transaction.txn_type == "failed")))) == 2
