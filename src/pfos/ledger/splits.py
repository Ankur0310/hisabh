"""Sharing a bill between people.

A split turns the part of a payment that is not mine into amounts others owe me.
Shares always add up to the bill exactly; leftover paise from rounding go to the payer.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

from pfos.ledger.accounts import payable_code, receivable_code
from pfos.ledger.journal import Entry, Posting

ME: None = None  # a participant of None means the owner of the ledger


class SplitMethod(str, Enum):
    EQUAL = "equal"
    EXACT = "exact"  # values are paise
    PERCENT = "percent"  # values are basis points, summing to 10_000


@dataclass(frozen=True)
class Share:
    person: str | None  # None = me
    amount_paise: int


def allocate(
    total_paise: int,
    participants: Sequence[str | None],
    method: SplitMethod = SplitMethod.EQUAL,
    values: Sequence[int] | None = None,
    payer: str | None = ME,
) -> list[Share]:
    """Divide total_paise between participants. The result always sums to total_paise exactly."""
    if total_paise <= 0:
        raise ValueError("A split needs a positive total")
    if not participants:
        raise ValueError("A split needs at least one participant")
    if len(set(participants)) != len(participants):
        raise ValueError("Each participant can appear only once")
    if payer not in participants:
        raise ValueError("The payer must be one of the participants")
    n = len(participants)

    if method is SplitMethod.EXACT:
        if values is None or len(values) != n:
            raise ValueError("Exact split needs one amount per participant")
        if any(v < 0 for v in values) or sum(values) != total_paise:
            raise ValueError(f"Exact shares must be non-negative and add up to {total_paise} paise")
        amounts = list(values)
    elif method is SplitMethod.PERCENT:
        if values is None or len(values) != n:
            raise ValueError("Percent split needs one value per participant")
        if any(v < 0 for v in values) or sum(values) != 10_000:
            raise ValueError("Percent shares are basis points and must add up to 10,000")
        amounts = [total_paise * v // 10_000 for v in values]
    else:
        amounts = [total_paise // n] * n

    leftover = total_paise - sum(amounts)
    amounts[list(participants).index(payer)] += leftover
    return [Share(p, a) for p, a in zip(participants, amounts, strict=True)]


def split_bill_entry(
    day: date,
    description: str,
    paid_from: str,
    expense_account: str,
    shares: Sequence[Share],
    payer: str | None = ME,
) -> Entry:
    """One entry for a shared bill.

    I paid (payer is ME): paid_from -total, expense +my share, each friend's receivable +their share.
    A friend paid: expense +my share, my payable to that friend -my share (paid_from is ignored).
    """
    total = sum(s.amount_paise for s in shares)
    mine = sum(s.amount_paise for s in shares if s.person is ME)
    postings: list[Posting] = []
    if payer is ME:
        postings.append(Posting(paid_from, -total))
        if mine:
            postings.append(Posting(expense_account, mine))
        for s in shares:
            if s.person is not ME and s.amount_paise:
                postings.append(Posting(receivable_code(s.person), s.amount_paise))
    else:
        if not mine:
            raise ValueError("If someone else paid and I had no share, there is nothing to record")
        postings.append(Posting(expense_account, mine))
        postings.append(Posting(payable_code(payer), -mine))
    return Entry(day, description, tuple(postings), source="split")
