"""Editing one imported row in the transaction editor keeps its direction and its import identity."""

from datetime import date

import pytest
from sqlalchemy import select

from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from pfos.services import accounts as acct_svc


@pytest.fixture
def data(logged_in):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings"))
        rows = [
            ("out", 600000, "UPI/NEHA/HDFC/1/UPI"),
            ("in", 180000, "UPI/CR/2/ARJUN/SBIN/3/Paym"),
            ("out", 21000, "UPI/SARTHAK/KKBK/4/UPI"),
            ("in", 4700, "NEFT*HDFC*MUTHOOT"),
        ]
        ids = []
        for i, (d, amt, n) in enumerate(rows):
            t = Transaction(
                account_id=sbi.id,
                date=date(2026, 10, 10 + i),
                amount_paise=amt,
                direction=d,
                txn_type="unclassified",
                raw_narration=n,
                import_id=99,
                fingerprint=f"fp{i}",
                review_status="needs_review",
                tag_source="none",
            )
            s.add(t)
            s.flush()
            ids.append(t.id)
        cats = {c.name: c.id for c in s.scalars(select(Category))}
    return logged_in, ids, cats


def test_single_edit_of_imported_row_keeps_direction(data):
    c, ids, cats = data
    with session_scope() as s:
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings")).id
    form = c.get(f"/api/v1/txn/{ids[0]}").json()
    assert form["direction"] == "out" and form["oneSided"] and "Money lent" in [x["label"] for x in form["types"]]
    r = c.post(
        f"/api/v1/txn/{ids[0]}",
        json={
            "txn_type": "investment",
            "amount": "6000",
            "date": "2026-10-10",
            "account_id": sbi,
            "payment_method": "upi",
        },
    )
    assert r.status_code == 200, r.text
    with session_scope() as s:
        rows = list(s.scalars(select(Transaction).where(Transaction.raw_narration == "UPI/NEHA/HDFC/1/UPI")))
        assert len(rows) == 1 and rows[0].txn_type == "investment" and rows[0].direction == "out"
        assert rows[0].review_status == "reviewed" and rows[0].fingerprint == "fp0"  # import identity kept
