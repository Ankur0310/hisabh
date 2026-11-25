"""Bulk tagging on the Transactions list, and returning to the same filtered list after edits."""

from datetime import date

import pytest
from sqlalchemy import select

from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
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


LIST = "/transactions?start=2026-10-01&end=2026-10-31&type=unclassified"


def test_save_many_rows_at_once_and_return_to_filter(data):
    c, ids, cats = data
    r = c.post(
        "/transactions/bulk",
        data={
            "next": LIST,
            f"set_{ids[0]}": "lent|",  # money out → lent
            f"set_{ids[1]}": f"income|{cats['Other Income']}",  # money in → income
            f"set_{ids[2]}": f"expense|{cats['Cafés & Snacks']}",  # money out → expense
        },
        follow_redirects=False,
    )
    assert (
        r.status_code == 303
        and r.headers["location"].startswith(LIST)
        and "Saved+3" in r.headers["location"].replace("%20", "+")
    )
    with session_scope() as s:
        t = {x.id: x for x in s.scalars(select(Transaction))}
        assert t[ids[0]].txn_type == "lent" and t[ids[0]].review_status == "reviewed"
        assert t[ids[1]].category_id == cats["Other Income"]
        assert t[ids[2]].category_id == cats["Cafés & Snacks"] and t[ids[3]].txn_type == "unclassified"
        r2 = calc.income_and_expenses(list(t.values()), date(2026, 10, 1), date(2026, 10, 31))
        assert r2["income"] == 180000 and r2["expenses"] == 21000  # lent isn't an expense
    page = c.get(LIST).text  # filter still applied: only 1 left
    assert "MUTHOOT" in page and "NEHA" not in page


def test_bulk_set_selected_rows(data):
    c, ids, cats = data
    c.post("/transactions/bulk", data={"next": LIST, "ids": [str(ids[1]), str(ids[3])], "bulk_set": "transfer|"})
    with session_scope() as s:
        assert {s.get(Transaction, i).txn_type for i in (ids[1], ids[3])} == {"transfer"}


def test_choice_that_doesnt_fit_direction_is_skipped(data):
    c, ids, cats = data
    r = c.post("/transactions/bulk", data={"next": LIST, f"set_{ids[0]}": f"income|{cats['Salary']}"})
    assert "skipped" in r.text
    with session_scope() as s:
        assert s.get(Transaction, ids[0]).txn_type == "unclassified"


def test_list_has_bulk_controls_and_edit_links_keep_filter(data):
    c, ids, _ = data
    page = c.get(LIST).text
    assert 'id="bulk-form"' in page and f'name="set_{ids[0]}"' in page
    assert ("next=%2Ftransactions%3Fstart%3D2026-10-01" in page) or ("next=/transactions%3Fstart%3D2026-10-01" in page)


def test_single_edit_of_imported_row_keeps_direction_and_returns(data):
    c, ids, cats = data
    with session_scope() as s:
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings")).id
    form = c.get(f"/transactions/{ids[0]}/edit?next={LIST.replace('&', '%26').replace('?', '%3F')}").text
    assert "money <strong>out</strong>" in form and "Money lent" in form
    r = c.post(
        f"/transactions/{ids[0]}/edit",
        data={
            "next": LIST,
            "txn_type": "investment",
            "amount": "6000",
            "date": "2026-10-10",
            "account_id": sbi,
            "payment_method": "upi",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith(LIST)
    with session_scope() as s:
        rows = list(s.scalars(select(Transaction).where(Transaction.raw_narration == "UPI/NEHA/HDFC/1/UPI")))
        assert len(rows) == 1 and rows[0].txn_type == "investment" and rows[0].direction == "out"
        assert rows[0].review_status == "reviewed" and rows[0].fingerprint == "fp0"  # import identity kept


def test_open_redirect_blocked(data):
    c, ids, _ = data
    r = c.post(
        "/transactions/bulk", data={"next": "https://evil.example", f"set_{ids[0]}": "lent|"}, follow_redirects=False
    )
    assert r.headers["location"].startswith("/transactions")
