"""M1: accounts, manual transactions, balances and totals (BR §4, §5.2, §5.3, §5.13)."""

from datetime import date

import pytest
from sqlalchemy import select

from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import transactions as svc

D = date(2026, 10, 5)


@pytest.fixture
def db(client):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings"))
        sbi.opening_balance_paise = 100_000_00
        zet = s.scalar(select(Account).where(Account.name == "SBM ZET card"))
        zet.opening_balance_paise = 5_000_00
        s.scalar(select(Account).where(Account.name == "SBM ZET FD")).opening_balance_paise = 15_300_00
    return client


def acct(s, name):
    return s.scalar(select(Account).where(Account.name == name))


def cat(s, name):
    return s.scalar(select(Category).where(Category.name == name))


def all_txns(s):
    return list(s.scalars(select(Transaction)))


def test_default_categories_seeded(client):
    with session_scope() as s:
        names = {c.name for c in s.scalars(select(Category))}
    assert {"UPI Payment", "Salary", "Food Delivery", "Cashback & Rewards", "Fees & Charges"} <= names


def test_owner_accounts_created_once_and_linked(db):
    with session_scope() as s:
        assert acct_svc.create_owner_accounts(s, date(2026, 6, 1)) == 0
        assert len(acct_svc.list_accounts(s)) == 13
        assert acct(s, "SBM ZET card").linked_account.name == "SBM ZET FD"
        assert acct(s, "SBM novio card").linked_account.name == "SBM novio FD"


def test_expense_reduces_bank_and_counts_as_expense(db):
    with session_scope() as s:
        svc.create(
            s, svc.TxnInput("expense", D, 250_00, acct(s, "SBI savings").id, category_id=cat(s, "Food Delivery").id)
        )
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[acct(s, "SBI savings").id] == 99_750_00
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert r["expenses"] == 250_00 and r["income"] == 0


def test_card_expense_increases_outstanding_not_fd(db):
    with session_scope() as s:
        svc.create(
            s,
            svc.TxnInput(
                "expense", D, 1_000_00, acct(s, "SBM ZET card").id, category_id=cat(s, "Groceries & Quick Commerce").id
            ),
        )
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[acct(s, "SBM ZET card").id] == 6_000_00
        assert b[acct(s, "SBM ZET FD").id] == 15_300_00


def test_card_bill_payment_is_transfer_no_double_count(db):
    """BR-T5 / PRD: card bill settlement must not create duplicate expenses."""
    with session_scope() as s:
        zet, sbi = acct(s, "SBM ZET card").id, acct(s, "SBI savings").id
        svc.create(s, svc.TxnInput("expense", D, 1_000_00, zet, category_id=cat(s, "Food Delivery").id))
        svc.create(s, svc.TxnInput("transfer", D, 6_000_00, sbi, to_account_id=zet))
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[acct(s, "SBM ZET card").id] == 0
        assert b[acct(s, "SBI savings").id] == 94_000_00
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert r["expenses"] == 1_000_00


def test_transfer_does_not_change_net_worth_or_reports(db):
    with session_scope() as s:
        before = calc.net_worth(acct_svc.list_accounts(s), all_txns(s)).value
        svc.create(
            s,
            svc.TxnInput(
                "transfer", D, 10_000_00, acct(s, "SBI savings").id, to_account_id=acct(s, "Kotak savings").id
            ),
        )
    with session_scope() as s:
        after = calc.net_worth(acct_svc.list_accounts(s), all_txns(s)).value
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert before == after and r["income"] == 0 and r["expenses"] == 0
        b = acct_svc.balances(s)
        assert b[acct(s, "Kotak savings").id] == 10_000_00


def test_investment_is_not_expense_and_keeps_net_worth(db):
    with session_scope() as s:
        before = calc.net_worth(acct_svc.list_accounts(s), all_txns(s)).value
        svc.create(
            s,
            svc.TxnInput(
                "investment", D, 10_000_00, acct(s, "SBI savings").id, to_account_id=acct(s, "INDmoney Mutual funds").id
            ),
        )
    with session_scope() as s:
        assert calc.net_worth(acct_svc.list_accounts(s), all_txns(s)).value == before
        assert calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))["expenses"] == 0
        assert acct_svc.balances(s)[acct(s, "INDmoney Mutual funds").id] == 10_000_00


def test_net_worth_formula(db):
    """Net worth = assets − liabilities: 1,00,000 SBI + 15,300 FD − 5,000 ZET due."""
    with session_scope() as s:
        nw = calc.net_worth(acct_svc.list_accounts(s), all_txns(s))
        assert nw.value == 100_000_00 + 15_300_00 - 5_000_00


def test_income_and_savings_rate(db):
    with session_scope() as s:
        sbi = acct(s, "SBI savings").id
        svc.create(s, svc.TxnInput("income", D, 100_000_00, sbi, category_id=cat(s, "Salary").id))
        svc.create(s, svc.TxnInput("expense", D, 25_000_00, sbi, category_id=cat(s, "Rent & Housing").id))
    with session_scope() as s:
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert r["savings"] == 75_000_00 and r["savings_rate"] == pytest.approx(0.75)


def test_refund_reduces_expense(db):
    with session_scope() as s:
        sbi, shop = acct(s, "SBI savings").id, cat(s, "Online Shopping").id
        svc.create(s, svc.TxnInput("expense", D, 2_000_00, sbi, category_id=shop))
        svc.create(s, svc.TxnInput("refund", D, 500_00, sbi, category_id=shop))
    with session_scope() as s:
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert r["expenses"] == 1_500_00 and r["by_category"][cat(s, "Online Shopping").id] == 1_500_00


def test_split_must_add_up(db):
    with session_scope() as s:
        sbi = acct(s, "SBI savings").id
        groc, home = cat(s, "Groceries & Quick Commerce").id, cat(s, "Miscellaneous").id
        with pytest.raises(svc.ValidationError):
            svc.create(s, svc.TxnInput("expense", D, 2_000_00, sbi, splits=[(groc, 1_500_00), (home, 400_00)]))
        svc.create(s, svc.TxnInput("expense", D, 2_000_00, sbi, splits=[(groc, 1_500_00), (home, 500_00)]))
    with session_scope() as s:
        r = calc.income_and_expenses(all_txns(s), date(2026, 10, 1), date(2026, 10, 31))
        assert r["by_category"][cat(s, "Groceries & Quick Commerce").id] == 1_500_00
        assert r["by_category"][cat(s, "Miscellaneous").id] == 500_00


@pytest.mark.parametrize(
    "inp,msg",
    [
        (dict(txn_type="expense", amount_paise=0), "more than zero"),
        (dict(txn_type="expense", category_id=None), "category"),
        (dict(txn_type="transfer", to_account_id=None), "'to' account"),
    ],
)
def test_validation(db, inp, msg):
    with session_scope() as s:
        base = dict(
            txn_type="expense",
            date=D,
            amount_paise=100_00,
            account_id=acct(s, "SBI savings").id,
            category_id=cat(s, "Food Delivery").id,
        )
        base.update(inp)
        with pytest.raises(svc.ValidationError, match=msg):
            svc.create(s, svc.TxnInput(**base))


def test_income_category_rejected_for_expense(db):
    with session_scope() as s:
        with pytest.raises(svc.ValidationError, match="expense category"):
            svc.create(
                s, svc.TxnInput("expense", D, 100_00, acct(s, "SBI savings").id, category_id=cat(s, "Salary").id)
            )


def test_edit_and_delete_pair_together(db):
    with session_scope() as s:
        rows = svc.create(
            s,
            svc.TxnInput("transfer", D, 1_000_00, acct(s, "SBI savings").id, to_account_id=acct(s, "Kotak savings").id),
        )
        tid = rows[0].id
    with session_scope() as s:
        t = s.get(Transaction, tid)
        inp = svc.to_input(s, t)
        inp.amount_paise = 2_000_00
        svc.update(s, t, inp)
    with session_scope() as s:
        txns = all_txns(s)
        assert len(txns) == 2 and all(t.amount_paise == 2_000_00 for t in txns)
        svc.delete(s, txns[0])
    with session_scope() as s:
        assert all_txns(s) == []


def test_edit_keeps_original_narration(db):
    with session_scope() as s:
        t = svc.create(
            s, svc.TxnInput("expense", D, 100_00, acct(s, "SBI savings").id, category_id=cat(s, "UPI Payment").id)
        )[0]
        t.raw_narration = "UPI/DR/123/LEAF N LOV/HDFC/vyapar/UPI"
        tid = t.id
    with session_scope() as s:
        t = s.get(Transaction, tid)
        inp = svc.to_input(s, t)
        inp.category_id = cat(s, "Cafés & Snacks").id
        svc.update(s, t, inp)
    with session_scope() as s:
        t = all_txns(s)[0]
        assert t.raw_narration == "UPI/DR/123/LEAF N LOV/HDFC/vyapar/UPI" and t.category.name == "Cafés & Snacks"


def test_tags(db):
    with session_scope() as s:
        svc.create(
            s,
            svc.TxnInput(
                "expense",
                D,
                100_00,
                acct(s, "Cash").id,
                category_id=cat(s, "Travel").id,
                tags=["goa trip", " goa trip", ""],
            ),
        )
    with session_scope() as s:
        assert [t.name for t in all_txns(s)[0].tags] == ["goa trip"]
