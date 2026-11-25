"""Ledger accounts: one tree holding banks, cards, investments, people, income, expenses and equity.

Account codes are colon paths, e.g. ``Assets:Bank:SBI`` or ``Expenses:Food:Dining``.
The first segment fixes the account type.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AccountType(str, Enum):
    ASSET = "asset"
    LIABILITY = "liability"
    INCOME = "income"
    EXPENSE = "expense"
    EQUITY = "equity"

    @property
    def normal_sign(self) -> int:
        """+1 for debit-normal accounts (assets, expenses), -1 for credit-normal ones.

        Postings are stored debit-positive. Multiplying a raw balance by the normal sign
        gives the figure a person expects: money in the bank, amount owed on a card.
        """
        return 1 if self in (AccountType.ASSET, AccountType.EXPENSE) else -1


ROOTS: dict[str, AccountType] = {
    "Assets": AccountType.ASSET,
    "Liabilities": AccountType.LIABILITY,
    "Income": AccountType.INCOME,
    "Expenses": AccountType.EXPENSE,
    "Equity": AccountType.EQUITY,
}


def type_of(code: str) -> AccountType:
    root = code.split(":", 1)[0]
    if root not in ROOTS:
        raise ValueError(f"Account code must start with one of {sorted(ROOTS)}: {code!r}")
    return ROOTS[root]


def parent_of(code: str) -> str | None:
    return code.rsplit(":", 1)[0] if ":" in code else None


@dataclass(frozen=True)
class LedgerAccount:
    code: str
    name: str
    currency: str = "INR"

    def __post_init__(self) -> None:
        type_of(self.code)
        if any(not part.strip() for part in self.code.split(":")):
            raise ValueError(f"Empty segment in account code {self.code!r}")
        if len(self.currency) != 3 or not self.currency.isupper():
            raise ValueError(f"Currency must be a 3-letter code like INR: {self.currency!r}")

    @property
    def type(self) -> AccountType:
        return type_of(self.code)

    @property
    def parent(self) -> str | None:
        return parent_of(self.code)


# Accounts every user starts with. Banks, cards, platforms and people are added as they appear.
_STANDARD: list[tuple[str, str]] = [
    ("Assets", "Assets"),
    ("Assets:Bank", "Bank accounts"),
    ("Assets:Cash", "Cash"),
    ("Assets:FD", "Fixed deposits"),
    ("Assets:Invest", "Investments"),
    ("Assets:Receivable", "People owe me"),
    ("Liabilities", "Liabilities"),
    ("Liabilities:Card", "Credit cards"),
    ("Liabilities:Payable", "I owe people"),
    ("Income", "Income"),
    ("Income:Salary", "Salary"),
    ("Income:Interest", "Interest"),
    ("Income:Interest:Savings", "Savings interest"),
    ("Income:Interest:FD", "FD interest"),
    ("Income:Interest:Bonds", "Bond coupons"),
    ("Income:Dividends", "Dividends"),
    ("Income:CapitalGains", "Booked profit"),
    ("Income:CapitalGains:ShortTerm", "Short-term gains"),
    ("Income:CapitalGains:LongTerm", "Long-term gains"),
    ("Income:FXGain", "Currency gain"),
    ("Income:Family", "Money from family"),
    ("Income:Refunds", "Refunds"),
    ("Expenses", "Expenses"),
    ("Expenses:Fees", "Fees"),
    ("Expenses:Fees:Platform", "Platform fees"),
    ("Expenses:Fees:Brokerage", "Brokerage"),
    ("Expenses:Fees:Bank", "Bank charges"),
    ("Expenses:Fees:FXConversion", "Currency conversion cost"),
    ("Expenses:Taxes", "Taxes"),
    ("Expenses:Taxes:GST", "GST"),
    ("Expenses:Taxes:StampDuty", "Stamp duty"),
    ("Expenses:Taxes:TDS", "TDS"),
    ("Expenses:Taxes:STCG", "Short-term capital gains tax"),
    ("Expenses:Taxes:LTCG", "Long-term capital gains tax"),
    ("Expenses:CapitalLoss", "Booked loss"),
    ("Expenses:FXLoss", "Currency loss"),
    ("Expenses:Gifts", "Gifts and write-offs"),
    ("Expenses:Uncategorised", "Not yet classified"),
    ("Equity", "Equity"),
    ("Equity:Opening", "Opening balances"),
    ("Equity:Adjustments", "Adjustments"),
]


def standard_chart() -> list[LedgerAccount]:
    return [LedgerAccount(code, name) for code, name in _STANDARD]


def receivable_code(person_key: str) -> str:
    """The 'X owes me' account for a person."""
    return f"Assets:Receivable:{person_key}"


def payable_code(person_key: str) -> str:
    """The 'I owe X' account for a person."""
    return f"Liabilities:Payable:{person_key}"
