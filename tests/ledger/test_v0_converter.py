"""The V0 -> ledger converter on made-up V0 data covering every row type the real data has."""

from datetime import date

import pytest

from pfos.db.models import Account, Category, ImportBatch, ImportFile, Transaction
from pfos.legacy import v0
from pfos.store import ledger as store

D = date(2026, 11, 1)


def seed(s):
    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=50000_00, opening_date=D)
    card = Account(name="SBI Card", kind="credit_card", opening_balance_paise=2000_00, opening_date=D)
    stocks = Account(name="INDmoney Indian stocks", kind="investment", source_parser="indmoney_equity", opening_date=D)
    s.add_all([sbi, card, stocks])
    s.flush()
    dining = s.query(Category).filter_by(name="Restaurants", kind="expense").one()  # default, under Food & Dining
    salary = s.query(Category).filter_by(name="Salary", kind="income").one()  # default
    batch = ImportBatch(mode="initial", status="committed")
    s.add(batch)
    s.flush()
    f = ImportFile(
        batch_id=batch.id,
        account_id=sbi.id,
        original_name="sbi.pdf",
        stored_path="",
        file_hash="x" * 64,
        kind="pdf",
        status="committed",
    )
    s.add(f)
    s.flush()

    def t(acct, day, amount, direction, ttype, **kw):
        row = Transaction(
            account_id=acct.id, date=date(2026, 11, day), amount_paise=amount, direction=direction, txn_type=ttype, **kw
        )
        s.add(row)
        return row

    t(
        sbi,
        1,
        100000_00,
        "in",
        "income",
        category_id=salary.id,
        import_id=f.id,
        fingerprint="a",
        raw_narration="NEFT ACME PVT LTD",
    )
    t(
        sbi,
        2,
        800_00,
        "out",
        "expense",
        category_id=dining.id,
        import_id=f.id,
        fingerprint="b",
        raw_narration="UPI TOIT",
    )
    t(card, 3, 450_00, "out", "expense", category_id=dining.id, raw_narration="SWIGGY")
    # card bill: bank side from the statement, card side an app-made mirror (card statement not in yet)
    t(
        sbi,
        5,
        2450_00,
        "out",
        "transfer",
        import_id=f.id,
        fingerprint="c",
        transfer_group_id="g1",
        raw_narration="SBI CARD PAYMENT",
    )
    t(
        card,
        5,
        2450_00,
        "in",
        "transfer",
        transfer_group_id="g1",
        tag_source="card_mirror",
        raw_narration="Payment received",
    )
    # bank top-up to INDmoney and a buy on the platform -> both through the INDmoney wallet
    t(sbi, 6, 10000_00, "out", "investment", import_id=f.id, fingerprint="d", raw_narration="UPI/DR/1/INDMONEY/YESB/x")
    t(stocks, 7, 9990_00, "in", "investment", raw_narration="BUY TATAMOTORS")
    # lending
    t(
        sbi,
        8,
        5000_00,
        "out",
        "lent",
        import_id=f.id,
        fingerprint="e",
        counterparty_key="RAHULK",
        counterparty_name="Rahul K",
        raw_narration="UPI/DR/1/RAHUL K/SBIN/rahulk01/x",
    )
    t(
        sbi,
        20,
        3000_00,
        "in",
        "lent_repayment",
        import_id=f.id,
        fingerprint="f",
        counterparty_key="RAHULK",
        counterparty_name="Rahul K",
        raw_narration="UPI/CR/2/RAHUL K/SBIN/rahulk01/x",
    )
    t(sbi, 21, 99_00, "out", "unclassified", import_id=f.id, fingerprint="g", raw_narration="UPI ???")
    return sbi, card, stocks


def test_converter_matches_every_v0_balance(db):
    with db.session_scope() as s:
        seed(s)
    with db.session_scope() as s:
        rep = v0.convert(s)
    with db.session_scope() as s:
        par = v0.parity(s)
        assert all(p.ok for p in par), [(p.account, p.v0_paise, p.ledger_paise) for p in par if not p.ok]
        assert store.unbalanced_entries(s) == []
        assert v0.legacy_rows_converted(s) == (10, 10)
        cells, ok = v0.category_parity(s)
        assert cells == ok > 0
        b = store.account_balances(s)
    assert rep.statement_lines == 7  # only rows read from a statement file
    assert rep.transfer_pairs == 1 and rep.expected_postings == 1  # card mirror -> expected posting
    assert b["Expenses:Food & Dining:Restaurants"] == 1250_00  # bank dinner + card swiggy, under its parent
    assert b["Income:Salary"] == -100000_00
    assert b["Assets:Receivable:rahul-k"] == 2000_00  # lent 5,000, got 3,000 back, on Rahul's own account
    assert b["Assets:Invest:Wallet:INDmoney"] == 10000_00 - 9990_00  # top-up in, buy out: Rs 10 left on the platform
    assert "Assets:Clearing:Unmatched" not in b
    assert b["Assets:Clearing:Unclassified"] == 99_00
    assert b["Equity:Opening"] == -(50000_00 - 2000_00)  # bank asset minus card owed


def test_converter_refuses_to_run_twice(db):
    with db.session_scope() as s:
        seed(s)
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s, pytest.raises(RuntimeError, match="already has entries"):
        v0.convert(s)


def test_category_named_like_a_standard_account_keeps_its_link(db):
    """V0 'Salary' maps onto the standard Income:Salary account; the link to the V0 category must survive."""
    with db.session_scope() as s:
        seed(s)
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        salary = s.query(Category).filter_by(name="Salary", kind="income").one()
        assert store.get_account(s, "Income:Salary").legacy_category_id == salary.id


def test_two_categories_with_the_same_name_stay_apart(db):
    with db.session_scope() as s:
        sbi, _, _ = seed(s)
        twin = Category(name="Salary", kind="income")  # a custom twin of the default
        s.add(twin)
        s.flush()
        s.add(
            Transaction(
                account_id=sbi.id, date=D, amount_paise=500_00, direction="in", txn_type="income", category_id=twin.id
            )
        )
        twin_id = twin.id
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        twin_acct = store.get_account(s, f"Income:Salary #{twin_id}")
        assert twin_acct is not None and twin_acct.legacy_category_id == twin_id
        assert store.account_balances(s)[f"Income:Salary #{twin_id}"] == -500_00
        cells, ok = v0.category_parity(s)
        assert cells == ok
