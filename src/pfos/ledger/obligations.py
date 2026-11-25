"""Who owes whom, and how payments clear it.

An Obligation is one amount a person owes me (or I owe them), from a split, a loan or a shared
subscription. Settlements apply payments to open obligations, oldest first. A payment larger
than everything open leaves an overpayment, which the caller records as money I now owe back.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from pfos.ledger.accounts import payable_code, receivable_code
from pfos.ledger.journal import Entry, Posting


class Direction(str, Enum):
    THEY_OWE_ME = "they_owe_me"
    I_OWE = "i_owe"


class ObligationKind(str, Enum):
    SPLIT = "split"
    LOAN = "loan"
    SUBSCRIPTION = "subscription"
    OVERPAYMENT = "overpayment"


class ObligationStatus(str, Enum):
    OPEN = "open"
    PART_PAID = "part_paid"
    SETTLED = "settled"
    WRITTEN_OFF = "written_off"


@dataclass
class Obligation:
    id: int
    person: str
    direction: Direction
    kind: ObligationKind
    amount_paise: int
    opened_on: date
    settled_paise: int = 0
    written_off_paise: int = 0
    written_off_reason: str = ""

    def __post_init__(self) -> None:
        if self.amount_paise <= 0:
            raise ValueError("An obligation must be for a positive amount")

    @property
    def outstanding_paise(self) -> int:
        return self.amount_paise - self.settled_paise - self.written_off_paise

    @property
    def status(self) -> ObligationStatus:
        if self.written_off_paise:
            return ObligationStatus.WRITTEN_OFF
        if self.outstanding_paise == 0:
            return ObligationStatus.SETTLED
        if self.settled_paise:
            return ObligationStatus.PART_PAID
        return ObligationStatus.OPEN

    def apply(self, paise: int) -> int:
        """Apply up to paise to this obligation; return how much was used."""
        if paise <= 0:
            raise ValueError("A settlement must be positive")
        used = min(paise, self.outstanding_paise)
        self.settled_paise += used
        return used

    def write_off(self, reason: str) -> int:
        """Close what is left, e.g. as a gift. Returns the amount written off."""
        left = self.outstanding_paise
        if left == 0:
            raise ValueError("Nothing left to write off")
        self.written_off_paise = left
        self.written_off_reason = reason
        return left


@dataclass(frozen=True)
class Allocation:
    obligation_id: int
    amount_paise: int


@dataclass(frozen=True)
class PaymentResult:
    allocations: tuple[Allocation, ...]
    overpayment_paise: int


def apply_payment(obligations: Sequence[Obligation], person: str, paise: int, direction: Direction) -> PaymentResult:
    """Apply a payment from (or to) a person to their open obligations, oldest first."""
    if paise <= 0:
        raise ValueError("A payment must be positive")
    open_ones = sorted(
        (o for o in obligations if o.person == person and o.direction is direction and o.outstanding_paise > 0),
        key=lambda o: (o.opened_on, o.id),
    )
    left = paise
    allocs: list[Allocation] = []
    for o in open_ones:
        if left == 0:
            break
        used = o.apply(left)
        allocs.append(Allocation(o.id, used))
        left -= used
    return PaymentResult(tuple(allocs), left)


def settlement_entry(day: date, person: str, paise: int, cash_account: str, direction: Direction) -> Entry:
    """Money received from a person who owed me (or paid to a person I owed)."""
    if direction is Direction.THEY_OWE_ME:
        lines = (Posting(cash_account, paise), Posting(receivable_code(person), -paise))
        text = f"{person} paid me back"
    else:
        lines = (Posting(payable_code(person), paise), Posting(cash_account, -paise))
        text = f"I paid {person} back"
    return Entry(day, text, lines, source="settlement")


def write_off_entry(day: date, person: str, paise: int, reason: str, account: str = "Expenses:Gifts") -> Entry:
    """Close what a person still owes me as a gift or loss."""
    return Entry(
        day,
        f"Written off: {person} ({reason})",
        (Posting(account, paise), Posting(receivable_code(person), -paise)),
        source="settlement",
    )
