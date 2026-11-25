"""Entries and postings: the heart of the ledger.

An Entry is one money event (a bill, a salary, a card payment). Its Postings are the plus and
minus lines, one account each, stored in INR paise, debit-positive. The single invariant:

    sum(posting.amount_paise for posting in entry.postings) == 0

An Entry that breaks it cannot be constructed.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from pfos.ledger.accounts import type_of


class UnbalancedEntryError(ValueError):
    """Raised when an entry's postings do not add up to zero."""


class PostingStatus(str, Enum):
    CONFIRMED = "confirmed"  # proved by a statement line
    EXPECTED = "expected"  # e.g. a card payment seen on the bank side, card statement not yet in


@dataclass(frozen=True)
class Posting:
    account: str
    amount_paise: int
    status: PostingStatus = PostingStatus.CONFIRMED
    statement_line_id: int | None = None
    # Foreign-currency postings (US stocks) keep the original amount and the rate used.
    currency: str = "INR"
    foreign_amount_minor: int | None = None
    fx_rate_micro: int | None = None  # rupees per unit x 1,000,000, e.g. 86.95 -> 86_950_000
    memo: str = ""

    def __post_init__(self) -> None:
        type_of(self.account)
        if not isinstance(self.amount_paise, int) or isinstance(self.amount_paise, bool):
            raise TypeError(f"amount_paise must be an int (paise), got {type(self.amount_paise).__name__}")
        if self.amount_paise == 0:
            raise ValueError(f"Zero-amount posting to {self.account}")
        if self.currency == "INR":
            if self.foreign_amount_minor is not None or self.fx_rate_micro is not None:
                raise ValueError("INR postings carry no foreign amount or rate")
        else:
            if self.foreign_amount_minor is None or self.fx_rate_micro is None:
                raise ValueError(f"{self.currency} posting needs foreign_amount_minor and fx_rate_micro")
            if self.fx_rate_micro <= 0:
                raise ValueError("fx_rate_micro must be positive")
            if (self.foreign_amount_minor > 0) != (self.amount_paise > 0):
                raise ValueError("Foreign amount and INR amount must have the same sign")


@dataclass(frozen=True)
class Entry:
    date: date
    description: str
    postings: tuple[Posting, ...]
    source: str = "manual"  # statement | manual | rule | split | settlement | system
    meta: dict[str, str] = field(default_factory=dict, compare=False, hash=False)

    def __post_init__(self) -> None:
        if len(self.postings) < 2:
            raise UnbalancedEntryError(f"{self.description!r}: an entry needs at least two postings")
        total = sum(p.amount_paise for p in self.postings)
        if total != 0:
            raise UnbalancedEntryError(f"{self.description!r}: postings sum to {total} paise, not 0")

    @property
    def accounts(self) -> set[str]:
        return {p.account for p in self.postings}

    @property
    def is_confirmed(self) -> bool:
        return all(p.status is PostingStatus.CONFIRMED for p in self.postings)


def entry(day: date, description: str, *lines: tuple[str, int], source: str = "manual") -> Entry:
    """Shorthand: entry(d, "Zepto", ("Expenses:Groceries", 2000_00), ("Assets:Bank:SBI", -2000_00))."""
    return Entry(day, description, tuple(Posting(acct, amt) for acct, amt in lines), source=source)


def balances(entries: Iterable[Entry], *, include_expected: bool = True, rollup: bool = False) -> dict[str, int]:
    """Raw debit-positive balance per account. With rollup=True, parents include their children."""
    out: dict[str, int] = {}
    for e in entries:
        for p in e.postings:
            if not include_expected and p.status is PostingStatus.EXPECTED:
                continue
            codes = [p.account]
            if rollup:
                parts = p.account.split(":")
                codes = [":".join(parts[:i]) for i in range(1, len(parts) + 1)]
            for code in codes:
                out[code] = out.get(code, 0) + p.amount_paise
    return out


def natural_balance(account: str, raw_paise: int) -> int:
    """Flip credit-normal accounts so a card shows what you owe and income shows what you earned."""
    return raw_paise * type_of(account).normal_sign
