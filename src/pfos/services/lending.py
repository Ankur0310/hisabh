"""Money lent and borrowed, per person (BR-B1–B6)."""

from collections import defaultdict
from datetime import date

from sqlalchemy import select

from pfos.db.models import Transaction
from pfos.tagging.learned import fill_counterparty

LEND_TYPES = ("lent", "lent_repayment", "borrowed", "borrowed_repayment")


def people(s) -> list:
    rows = list(s.scalars(select(Transaction).where(Transaction.txn_type.in_(LEND_TYPES)).order_by(Transaction.date)))
    by = defaultdict(
        lambda: {"name": "", "lent": 0, "repaid": 0, "borrowed": 0, "paid_back": 0, "rows": [], "last": None}
    )
    for t in rows:
        fill_counterparty(t)
        p = by[t.counterparty_key or t.description or "Unknown"]
        p["name"] = p["name"] or t.counterparty_name or t.description or t.counterparty_key
        p[
            {"lent": "lent", "lent_repayment": "repaid", "borrowed": "borrowed", "borrowed_repayment": "paid_back"}[
                t.txn_type
            ]
        ] += t.amount_paise
        p["rows"].append(t)
        p["last"] = t.date
    out = []
    for key, p in by.items():
        p["key"] = key
        p["receivable"] = p["lent"] - p["repaid"]
        p["payable"] = p["borrowed"] - p["paid_back"]
        out.append(p)
    out.sort(key=lambda p: (-(abs(p["receivable"]) + abs(p["payable"])), p["name"]))
    return out


def possible_repayments(s, owed_keys: set) -> list:
    """Money in from someone who owes you, not yet marked as a repayment (BR-B5)."""
    if not owed_keys:
        return []
    q = select(Transaction).where(
        Transaction.direction == "in",
        Transaction.counterparty_key.in_(owed_keys),
        Transaction.txn_type.notin_(LEND_TYPES + ("transfer",)),
        Transaction.transfer_group_id.is_(None),
    )
    return list(s.scalars(q.order_by(Transaction.date.desc())))


def overdue(p: dict, today: date, days: int = 60) -> bool:
    return p["receivable"] > 0 and p["last"] and (today - p["last"]).days > days
