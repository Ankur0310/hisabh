"""What the Today and Money screens show, read straight from the ledger.

Balances use the natural sign: an asset is what you have, a card or a debt is what you owe.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import EntryRow, LedgerAccountRow, PostingRow, StatementLineRow
from pfos.db.models import Account, Transaction
from pfos.store import ledger as store

GROUPS = [  # code prefix -> heading, in screen order
    ("Assets:Bank", "Bank accounts"),
    ("Assets:Cash", "Cash"),
    ("Assets:FD", "Fixed deposits"),
    ("Liabilities:Card", "Cards"),
    ("Assets:Invest", "Investments"),
    ("Liabilities:Loan", "Loans"),
]
MONEY_MOVES = ("Assets:Bank", "Assets:Cash", "Assets:FD", "Liabilities:Card")
LOANS = "Liabilities:Loan:"
LOAN_INTEREST = "Expenses:Loan interest:"


def has_ledger(s: Session) -> bool:
    return bool(s.scalar(select(func.count()).select_from(EntryRow)))


@dataclass(frozen=True)
class AccountLine:
    code: str
    name: str
    group: str
    balance_paise: int  # natural sign: what you have (assets) or what you owe (cards)
    is_liability: bool
    as_of: date | None  # last statement line on the account
    currency: str = "INR"
    own_minor: int = 0  # the balance in the account's own currency (same as balance_paise for rupees)


def _group(code: str) -> str | None:
    for prefix, label in GROUPS:
        if code == prefix or code.startswith(prefix + ":"):
            return label
    return None


def my_accounts(s: Session) -> list[AccountLine]:
    """The owner's real accounts (the ones statements come from), grouped and in screen order."""
    raw = store.account_balances(s)
    last = dict(
        s.execute(
            select(StatementLineRow.ledger_account_id, func.max(StatementLineRow.date))
            .where(StatementLineRow.import_file_id.is_not(None))  # a statement's lines, not SMS lines
            .group_by(StatementLineRow.ledger_account_id)
        )
        .tuples()
        .all()
    )
    out: list[AccountLine] = []
    rows = s.scalars(
        select(LedgerAccountRow)
        .where(LedgerAccountRow.legacy_account_id.is_not(None), LedgerAccountRow.is_archived.is_(False))
        .order_by(LedgerAccountRow.code)
    )
    foreign = dict(
        s.execute(
            select(PostingRow.account_id, func.sum(PostingRow.foreign_amount_minor))
            .where(PostingRow.currency != "INR")
            .group_by(PostingRow.account_id)
        )
        .tuples()
        .all()
    )
    currency = dict(s.execute(select(Account.id, Account.currency)).tuples().all())
    for a in rows:
        g = _group(a.code)
        if g is None:
            continue
        liab = a.type == "liability"
        bal = raw.get(a.code, 0)
        cur = (currency.get(a.legacy_account_id) if a.legacy_account_id else None) or "INR"
        own = int(foreign.get(a.id) or 0) if cur != "INR" else bal
        out.append(
            AccountLine(a.code, a.name, g, -bal if liab else bal, liab, last.get(a.id), cur, -own if liab else own)
        )
    order = {label: i for i, (_, label) in enumerate(GROUPS)}
    return sorted(out, key=lambda x: (order[x.group], x.code))


def total_paise(accounts: list[AccountLine]) -> int:
    return sum(-a.balance_paise if a.is_liability else a.balance_paise for a in accounts)


def people_totals(s: Session) -> tuple[int, int]:
    """(friends owe me, I owe friends), from the person accounts."""
    raw = store.account_balances(s)
    owed = sum(v for k, v in raw.items() if k.startswith("Assets:Receivable:") and v > 0)
    owe = sum(-v for k, v in raw.items() if k.startswith("Liabilities:Payable:") and v < 0)
    return owed, owe


@dataclass(frozen=True)
class Month:
    income_paise: int
    spend: list[tuple[str, int]]  # (top-level category, paise), biggest first
    invested_paise: int  # net money moved from bank/card into investments
    repaid_paise: int = 0  # loan principal paid from bank/card (the interest is in spend)

    @property
    def spent_paise(self) -> int:
        return sum(v for _, v in self.spend)

    @property
    def kept_paise(self) -> int:
        return self.income_paise - self.spent_paise - self.invested_paise - self.repaid_paise


def month(s: Session, start: date, end: date) -> Month:
    live = store.live_entry_ids(s)
    q = (
        select(PostingRow.entry_id, LedgerAccountRow.code, LedgerAccountRow.type, PostingRow.amount_paise)
        .join(LedgerAccountRow, LedgerAccountRow.id == PostingRow.account_id)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .where(EntryRow.date >= start, EntryRow.date <= end)
    )
    income = 0
    spend: dict[str, int] = defaultdict(int)
    by_entry: dict[int, list[tuple[str, int]]] = defaultdict(list)
    for eid, code, typ, amt in s.execute(q).tuples():
        if eid not in live:
            continue
        if typ == "income":
            income -= amt
        elif typ == "expense":
            parts = code.split(":")
            spend[_plain(parts[1]) if len(parts) > 1 else "Other"] += amt
        by_entry[eid].append((code, amt))
    invested = repaid = 0
    for posts in by_entry.values():
        if any(c.startswith(MONEY_MOVES) for c, _ in posts):
            invested += sum(a for c, a in posts if c.startswith("Assets:Invest"))
            repaid += sum(a for c, a in posts if c.startswith(LOANS))
    top = sorted(((k, v) for k, v in spend.items() if v), key=lambda kv: -kv[1])
    return Month(income, top, invested, repaid)


def month_bounds(day: date) -> tuple[date, date]:
    start = date(day.year, day.month, 1)
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, date.fromordinal(nxt.toordinal() - 1)


def trend(s: Session, last: date, n: int = 6) -> list[tuple[date, Month]]:
    """The n months ending with the month of `last`, oldest first."""
    out = []
    y, m = last.year, last.month
    for _ in range(n):
        start, end = month_bounds(date(y, m, 1))
        out.append((start, month(s, start, end)))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return list(reversed(out))


def _plain(segment: str) -> str:
    """A category's name as the owner wrote it: the converter adds ' #<id>' to tell same-named ones apart.
    "UPI Payment" is the holding place for payments nobody has sorted yet, never a real category."""
    name = re.sub(r" #\d+$", "", segment)
    return "Not sorted yet" if name == "UPI Payment" else name


def fold(spend: list[tuple[str, int]], keep: int = 5) -> list[tuple[str, int]]:
    """Biggest `keep` categories, the rest as 'Everything else' (a 6th colour is never invented)."""
    if len(spend) <= keep + 1:
        return spend
    rest = sum(v for _, v in spend[keep:])
    return spend[:keep] + [("Everything else", rest)]


@dataclass(frozen=True)
class Line:
    entry_id: int
    date: date
    title: str  # payee or what it was
    text: str  # the statement's own words
    goes_to: str  # the other side, in plain words
    kind: str  # in | out | move | ask
    amount_paise: int  # + money into this account (a card payment), - money out (a purchase)
    balance_paise: int  # natural balance after this line
    interest_paise: int = 0  # the interest part of a loan payment (shown beside it)
    category: bool = False  # goes_to is a category (gets its icon); not a person's name
    from_sms: bool = False  # read from a bank SMS on the phone, until the statement takes its place


def _other_side(code: str, name: str) -> tuple[str, str]:
    """(plain words, kind) for the other side of a line."""
    if code.startswith("Assets:Clearing"):
        return "Needs your answer", "ask"
    if code.startswith(("Expenses:", "Income:")):
        parts = code.split(":")[1:]
        return " › ".join(_plain(p) for p in parts), "cat"
    if code.startswith("Assets:Receivable:") or code.startswith("Liabilities:Payable:"):
        return name, "person"
    if code.startswith("Equity:Failed"):
        return "Failed payment, money came back", "move"
    if code.startswith("Equity:History"):
        return "From before your statements", "move"
    if code.startswith("Equity:"):
        return "Opening balance", "move"
    if code.startswith("Assets:InTransit:"):
        return "On the way to " + code.rsplit(":", 1)[1], "move"
    if code.startswith("Assets:Invest:Wallet:"):
        return code.rsplit(":", 1)[1] + " wallet", "move"
    if code.startswith(LOANS):
        return "EMI, " + name, "move"
    return "Transfer, " + name, "move"


def _account_rows(s: Session, code: str) -> list[tuple[int, int, int, int, int | None, date]]:
    """(posting, entry, amount, running balance, statement line, date) for every live line, oldest first."""
    acct = store.get_account(s, code)
    if acct is None:
        return []
    liab = acct.type == "liability"
    live = store.live_entry_ids(s)
    q = (
        select(PostingRow.id, PostingRow.entry_id, PostingRow.amount_paise, PostingRow.currency,
               PostingRow.foreign_amount_minor, PostingRow.statement_line_id, EntryRow.date)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .where(PostingRow.account_id == acct.id)
        .order_by(EntryRow.date, EntryRow.id)
    )  # fmt: skip
    rows = []
    running = 0
    for pid, eid, amount, currency, foreign, sl_id, day in s.execute(q).tuples():
        if eid not in live:
            continue
        own = foreign if currency != "INR" and foreign is not None else amount
        running += -own if liab else own  # what you have, or what you owe on a card
        rows.append((pid, eid, own, running, sl_id, day))
    return rows


def balance_points(s: Session, code: str) -> list[tuple[date, int]]:
    """The running balance after each line, oldest first (for the chart and the line count)."""
    return [(r[5], r[3]) for r in _account_rows(s, code)]


def account_lines(s: Session, code: str, limit: int = 300, offset: int = 0) -> list[Line]:
    """The account's lines, newest first, skipping the newest `offset`: the running balance over its whole
    history, the details (other side, statement words, payee) only for the `limit` lines shown."""
    from sqlalchemy.orm import selectinload

    rows = _account_rows(s, code)
    end = len(rows) - max(0, offset)
    shown = [r[:5] for r in rows[max(0, end - limit) : max(0, end)]]
    if not shown:
        return []
    names = dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.name)).tuples().all())
    codes = dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.code)).tuples().all())
    entries = {
        e.id: e
        for e in s.scalars(
            select(EntryRow).where(EntryRow.id.in_([r[1] for r in shown])).options(selectinload(EntryRow.postings))
        )
    }
    sls = {
        sl.id: sl
        for sl in s.scalars(select(StatementLineRow).where(StatementLineRow.id.in_([r[4] for r in shown if r[4]])))
    }
    payees = dict(
        s.execute(
            select(Transaction.id, Transaction.counterparty_name).where(
                Transaction.id.in_([sl.legacy_transaction_id for sl in sls.values() if sl.legacy_transaction_id])
            )
        )
        .tuples()
        .all()
    )
    lines: list[Line] = []
    for pid, eid, amt, bal, sl_id in shown:
        e = entries[eid]
        others = [o for o in e.postings if o.id != pid]
        main = max(others, key=lambda o: abs(o.amount_paise), default=None)
        words, kind = ("", "move") if main is None else _other_side(codes[main.account_id], names[main.account_id])
        is_cat = kind == "cat"
        if kind in ("cat", "person"):
            kind = "in" if amt > 0 else "out"
        interest = sum(o.amount_paise for o in others if codes[o.account_id].startswith(LOAN_INTEREST))
        loan = next((o for o in others if codes[o.account_id].startswith(LOANS)), None)
        if code.startswith(LOANS) and main is not None and kind == "move" and words.startswith("Transfer, "):
            words = "Paid from " + names[main.account_id]
        elif loan is not None and not code.startswith(LOANS):  # an EMI seen from the paying account
            words, kind = "EMI, " + names[loan.account_id], "move"
        text, title = e.description, ""
        sl = sls.get(sl_id) if sl_id else None
        if sl is not None:
            text = sl.raw_text or text
            if sl.legacy_transaction_id is not None:
                title = payees.get(sl.legacy_transaction_id) or ""
        sms = sl is not None and sl.fingerprint.startswith("sms:")
        lines.append(
            Line(e.id, e.date, title or text[:48] or words, text, words, kind, amt, bal, interest, is_cat, sms)
        )
    return list(reversed(lines))
