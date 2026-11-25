from datetime import date

import pytest

from pfos.ledger import Direction, Obligation, ObligationKind, ObligationStatus, apply_payment, balances
from pfos.ledger.obligations import settlement_entry, write_off_entry

D1, D2 = date(2026, 12, 1), date(2026, 12, 3)
THEY = Direction.THEY_OWE_ME


def ob(id_, person, amount, day=D1):
    return Obligation(id_, person, THEY, ObligationKind.SPLIT, amount, day)


def test_part_payments_clear_step_by_step():
    o = ob(1, "rahul", 1000_00)
    apply_payment([o], "rahul", 600_00, THEY)
    assert o.status is ObligationStatus.PART_PAID and o.outstanding_paise == 400_00
    apply_payment([o], "rahul", 400_00, THEY)
    assert o.status is ObligationStatus.SETTLED


def test_one_payment_for_two_bills_oldest_first():
    dinner, cab = ob(1, "rahul", 1000_00, D1), ob(2, "rahul", 800_00, D2)
    r = apply_payment([cab, dinner], "rahul", 1800_00, THEY)
    assert [(a.obligation_id, a.amount_paise) for a in r.allocations] == [(1, 1000_00), (2, 800_00)]
    assert r.overpayment_paise == 0


def test_overpayment_is_returned_not_lost():
    o = ob(1, "rahul", 1000_00)
    r = apply_payment([o], "rahul", 1200_00, THEY)
    assert o.status is ObligationStatus.SETTLED and r.overpayment_paise == 200_00


def test_other_peoples_obligations_are_untouched():
    rahul, priya = ob(1, "rahul", 1000_00), ob(2, "priya", 1000_00)
    apply_payment([rahul, priya], "priya", 1000_00, THEY)
    assert rahul.status is ObligationStatus.OPEN and priya.status is ObligationStatus.SETTLED


def test_write_off_closes_the_rest_as_a_gift():
    o = ob(1, "priya", 1000_00)
    apply_payment([o], "priya", 300_00, THEY)
    assert o.write_off("birthday") == 700_00
    assert o.status is ObligationStatus.WRITTEN_OFF and o.outstanding_paise == 0
    with pytest.raises(ValueError):
        o.write_off("again")


def test_dinner_ledger_ends_at_zero_for_friends():
    from pfos.ledger import allocate, split_bill_entry

    bill = split_bill_entry(
        D1, "Dinner", "Assets:Bank:SBI", "Expenses:Food:Dining", allocate(3000_00, [None, "rahul", "priya"])
    )
    r = settlement_entry(D1, "rahul", 1000_00, "Assets:Bank:SBI", THEY)
    p = settlement_entry(date(2026, 12, 8), "priya", 1000_00, "Assets:Bank:SBI", THEY)
    b = balances([bill, r, p])
    assert b["Assets:Receivable:rahul"] == 0 and b["Assets:Receivable:priya"] == 0
    assert b["Expenses:Food:Dining"] == 1000_00 and b["Assets:Bank:SBI"] == -1000_00


def test_never_paid_written_off():
    from pfos.ledger import allocate, split_bill_entry

    bill = split_bill_entry(D1, "Dinner", "Assets:Bank:SBI", "Expenses:Food:Dining", allocate(2000_00, [None, "priya"]))
    w = write_off_entry(date(2027, 2, 1), "priya", 1000_00, "not chasing it")
    b = balances([bill, w])
    assert b["Assets:Receivable:priya"] == 0 and b["Expenses:Gifts"] == 1000_00


def test_i_owe_settlement_lowers_payable():
    e = settlement_entry(D1, "abhay", 500_00, "Assets:Bank:SBI", Direction.I_OWE)
    assert balances([e]) == {"Liabilities:Payable:abhay": 500_00, "Assets:Bank:SBI": -500_00}
