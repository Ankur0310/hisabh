from datetime import date

import pytest

from pfos.ledger import Entry, Posting, PostingStatus, UnbalancedEntryError, balances
from pfos.ledger.journal import entry, natural_balance

D = date(2026, 12, 1)


def test_balanced_entry_is_accepted():
    e = entry(D, "Zepto", ("Expenses:Food:Groceries", 2000_00), ("Assets:Bank:SBI", -2000_00))
    assert e.accounts == {"Expenses:Food:Groceries", "Assets:Bank:SBI"}


def test_unbalanced_entry_is_refused():
    with pytest.raises(UnbalancedEntryError, match="sum to 100 paise"):
        entry(D, "Typo", ("Expenses:Food", 2000_00), ("Assets:Bank:SBI", -1999_00))


def test_single_posting_is_refused():
    with pytest.raises(UnbalancedEntryError):
        Entry(D, "Half", (Posting("Assets:Bank:SBI", 0 + 1),))


@pytest.mark.parametrize("bad", [10.5, True, "100"])
def test_amounts_must_be_int_paise(bad):
    with pytest.raises(TypeError):
        Posting("Assets:Bank:SBI", bad)


def test_zero_posting_and_unknown_root_are_refused():
    with pytest.raises(ValueError):
        Posting("Assets:Bank:SBI", 0)
    with pytest.raises(ValueError):
        Posting("Bank:SBI", 100)


def test_card_bill_is_one_entry_and_card_shows_what_is_owed():
    swiggy = entry(D, "Swiggy on card", ("Expenses:Food:Delivery", 450_00), ("Liabilities:Card:ZET", -450_00))
    paid = entry(D, "Card bill", ("Liabilities:Card:ZET", 450_00), ("Assets:Bank:SBI", -450_00))
    b = balances([swiggy, paid])
    assert b["Liabilities:Card:ZET"] == 0
    assert natural_balance("Liabilities:Card:ZET", balances([swiggy])["Liabilities:Card:ZET"]) == 450_00


def test_expected_posting_counts_only_when_asked():
    pay = Entry(
        D,
        "Card bill, card statement not in yet",
        (
            Posting("Liabilities:Card:SBI", 12606_00, PostingStatus.EXPECTED),
            Posting("Assets:Bank:SBI", -12606_00),
        ),
    )
    assert balances([pay])["Liabilities:Card:SBI"] == 12606_00
    assert "Liabilities:Card:SBI" not in balances([pay], include_expected=False)


def test_rollup_adds_children_into_parents():
    e = entry(
        D, "Two foods", ("Expenses:Food:Dining", 300_00), ("Expenses:Food:Groceries", 200_00), ("Assets:Cash", -500_00)
    )
    b = balances([e], rollup=True)
    assert b["Expenses:Food"] == 500_00 and b["Expenses"] == 500_00 and b["Assets"] == -500_00


def test_platform_fee_gap_goes_to_fees():
    e = entry(
        D,
        "Money to INDmoney",
        ("Assets:Invest:IndianStocks", 9990_00),
        ("Expenses:Fees:Platform", 10_00),
        ("Assets:Bank:SBI", -10000_00),
    )
    assert balances([e])["Expenses:Fees:Platform"] == 10_00


def test_usd_posting_keeps_rate_and_must_be_consistent():
    p = Posting(
        "Assets:Invest:USStocks", 10000_00, currency="USD", foreign_amount_minor=11500, fx_rate_micro=86_956_521
    )
    assert p.foreign_amount_minor == 11500
    with pytest.raises(ValueError):
        Posting("Assets:Invest:USStocks", 10000_00, currency="USD")
    with pytest.raises(ValueError):
        Posting("Assets:Invest:USStocks", 10000_00, currency="USD", foreign_amount_minor=-11500, fx_rate_micro=1)
