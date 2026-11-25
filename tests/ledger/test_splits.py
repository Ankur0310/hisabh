from datetime import date

import pytest

from pfos.ledger import Share, SplitMethod, allocate, balances, split_bill_entry

D = date(2026, 12, 1)


def test_dinner_three_ways():
    shares = allocate(3000_00, [None, "rahul", "priya"])
    assert [s.amount_paise for s in shares] == [1000_00, 1000_00, 1000_00]
    e = split_bill_entry(D, "Dinner at Toit", "Assets:Bank:SBI", "Expenses:Food:Dining", shares)
    b = balances([e])
    assert b == {
        "Assets:Bank:SBI": -3000_00,
        "Expenses:Food:Dining": 1000_00,
        "Assets:Receivable:rahul": 1000_00,
        "Assets:Receivable:priya": 1000_00,
    }


def test_leftover_paise_go_to_the_payer():
    shares = allocate(3001_00, [None, "rahul", "priya"])
    assert [s.amount_paise for s in shares] == [1000_34, 1000_33, 1000_33]
    assert sum(s.amount_paise for s in shares) == 3001_00


def test_exact_and_percent_splits():
    exact = allocate(3000_00, [None, "rahul", "priya"], SplitMethod.EXACT, [1400_00, 800_00, 800_00])
    assert [s.amount_paise for s in exact] == [1400_00, 800_00, 800_00]
    pct = allocate(1000_01, [None, "rahul"], SplitMethod.PERCENT, [3333, 6667])
    assert sum(s.amount_paise for s in pct) == 1000_01
    with pytest.raises(ValueError):
        allocate(3000_00, [None, "rahul"], SplitMethod.EXACT, [1000_00, 1000_00])
    with pytest.raises(ValueError):
        allocate(3000_00, [None, "rahul"], SplitMethod.PERCENT, [5000, 4000])


def test_participants_must_be_unique_and_include_the_payer():
    with pytest.raises(ValueError):
        allocate(100_00, ["rahul", "rahul"], payer="rahul")
    with pytest.raises(ValueError):
        allocate(100_00, ["rahul", "priya"])


def test_friend_paid_so_i_owe_my_share():
    shares = [Share(None, 1000_00), Share("rahul", 2000_00)]
    e = split_bill_entry(D, "Rahul paid dinner", "Assets:Bank:SBI", "Expenses:Food:Dining", shares, payer="rahul")
    assert balances([e]) == {"Expenses:Food:Dining": 1000_00, "Liabilities:Payable:rahul": -1000_00}
