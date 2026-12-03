"""Pure calculations. Each returns a value and, where useful, an explanation (BR-S6)."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from pfos.domain.types import LIABILITY_KINDS, TXN_TYPES, signed_effect


@dataclass
class Explained:
    value: int
    formula: str
    parts: dict = field(default_factory=dict)


def account_balance(account, transactions: Iterable, as_of: date | None = None) -> int:
    """Opening balance + effect of every transaction on/after the opening date (up to as_of)."""
    bal = account.opening_balance_paise
    for t in transactions:
        if t.account_id != account.id:
            continue
        if as_of and t.date > as_of:
            continue
        bal += signed_effect(account.kind, t.direction, t.amount_paise)
    return bal


def category_amounts(t) -> list:
    """(category_id, paise) pairs for a transaction, respecting splits."""
    if t.splits:
        return [(s.category_id, s.amount_paise) for s in t.splits]
    return [(t.category_id, t.amount_paise)]


def income_and_expenses(transactions: Iterable, start: date, end: date) -> dict:
    """Totals for a period. Only income, expense, fee and refund count (BR-T2/T3)."""
    income = expenses = 0
    by_cat = defaultdict(int)
    for t in transactions:
        if not (start <= t.date <= end):
            continue
        tt = TXN_TYPES[t.txn_type]
        if tt.counts_income:
            income += t.amount_paise
            for cid, amt in category_amounts(t):
                by_cat[cid] += amt
        elif tt.counts_expense:
            sign = tt.counts_expense
            expenses += sign * t.amount_paise
            for cid, amt in category_amounts(t):
                by_cat[cid] += sign * amt
    savings = income - expenses
    rate = (savings / income) if income else None
    return {
        "income": income,
        "expenses": expenses,
        "savings": savings,
        "savings_rate": rate,
        "by_category": dict(by_cat),
    }


def lending_totals(transactions: Iterable, as_of: date | None = None) -> tuple:
    """(money lent still to come back, money borrowed still to pay back)."""
    lent = repaid_to_me = borrowed = repaid_by_me = 0
    for t in transactions:
        if as_of and t.date > as_of:
            continue
        if t.txn_type == "lent":
            lent += t.amount_paise
        elif t.txn_type == "lent_repayment":
            repaid_to_me += t.amount_paise
        elif t.txn_type == "borrowed":
            borrowed += t.amount_paise
        elif t.txn_type == "borrowed_repayment":
            repaid_by_me += t.amount_paise
    return max(0, lent - repaid_to_me), max(0, borrowed - repaid_by_me)


def net_worth(accounts: Iterable, transactions: list, as_of: date | None = None) -> Explained:
    """Basic net worth (BR-S4): bank + cash + FDs + investments + crypto + money lent
    − money borrowed − credit card outstanding."""
    parts = defaultdict(int)
    by_account = defaultdict(list)  # each line looked at once, not once per account (20 months x 15 accounts)
    for t in transactions:
        by_account[t.account_id].append(t)
    for a in accounts:
        bal = account_balance(a, by_account.get(a.id, ()), as_of)
        if a.kind in LIABILITY_KINDS:
            parts["credit_card_outstanding"] += bal
        else:
            parts[a.kind] += bal
    receivable, payable = lending_totals(transactions, as_of)
    parts["lent_outstanding"] = receivable
    parts["borrowed_outstanding"] = payable
    liabilities = parts["credit_card_outstanding"] + payable
    assets = sum(v for k, v in parts.items() if k not in ("credit_card_outstanding", "borrowed_outstanding"))
    return Explained(
        assets - liabilities,
        "bank + cash + FDs + investments + crypto + money lent − money borrowed − credit card outstanding",
        dict(parts),
    )
