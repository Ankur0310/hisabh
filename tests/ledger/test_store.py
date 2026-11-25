from datetime import date

import pytest
from sqlalchemy import text

from pfos.ledger import allocate, balances, split_bill_entry
from pfos.ledger.journal import entry
from pfos.ledger.obligations import Direction, settlement_entry
from pfos.store import ledger as store

D = date(2026, 12, 1)


def test_standard_chart_is_seeded_once(db):
    with db.session_scope() as s:
        added = store.seed_standard_chart(s)
        assert added > 30
        assert store.seed_standard_chart(s) == 0
        assert store.get_account(s, "Expenses:Fees:FXConversion").type == "expense"
        parent = store.get_account(s, "Expenses:Fees")
        assert store.get_account(s, "Expenses:Fees:Platform").parent_id == parent.id


def test_saved_entries_give_the_same_balances_as_the_domain(db):
    bill = split_bill_entry(
        D, "Dinner", "Assets:Bank:SBI", "Expenses:Food:Dining", allocate(3000_00, [None, "rahul", "priya"])
    )
    paid = settlement_entry(D, "rahul", 1000_00, "Assets:Bank:SBI", Direction.THEY_OWE_ME)
    with db.session_scope() as s:
        store.save_entry(s, bill)
        store.save_entry(s, paid)
    with db.session_scope() as s:
        assert store.account_balances(s) == balances([bill, paid])
        assert store.unbalanced_entries(s) == []


def test_reverse_undoes_without_deleting(db):
    e = entry(D, "Wrong import", ("Expenses:Food", 500_00), ("Assets:Bank:SBI", -500_00))
    with db.session_scope() as s:
        row = store.save_entry(s, e)
        store.reverse(s, row.id, D, "imported twice")
        assert all(v == 0 for v in store.account_balances(s).values())
        n_entries = s.execute(text("select count(*) from entries")).scalar_one()
        assert n_entries == 2
        with pytest.raises(ValueError, match="already reversed"):
            store.reverse(s, row.id, D, "again")


def test_events_are_append_only(db):
    e = entry(D, "Salary", ("Assets:Bank:SBI", 60000_00), ("Income:Salary", -60000_00))
    with db.session_scope() as s:
        store.save_entry(s, e)
    with db.session_scope() as s:
        with pytest.raises(Exception, match="append-only"):
            s.execute(text("update events set type = 'x'"))
    with db.session_scope() as s:
        with pytest.raises(Exception, match="append-only"):
            s.execute(text("delete from events"))


def test_database_refuses_a_zero_posting_written_around_the_domain(db):
    with db.session_scope() as s:
        acct = store.ensure_account(s, "Assets:Cash")
        s.execute(text("insert into entries (date, description, source) values ('2026-12-01', 'raw', 'manual')"))
        with pytest.raises(Exception, match="ck_posting_nonzero|CHECK"):
            s.execute(text(f"insert into postings (entry_id, account_id, amount_paise) values (1, {acct.id}, 0)"))
