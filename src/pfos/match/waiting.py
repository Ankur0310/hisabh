"""Rows still waiting for their other side, grouped by payee, and the owner's answers.

An answer is saved as a routing rule (payee + direction -> account) and applied the ledger way:
each waiting entry for that payee gets an exact reversal plus a corrected entry. Nothing is
edited or deleted; only the statement-line link moves to the corrected entry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import EntryRow, LedgerAccountRow, PostingRow, RoutingRuleRow
from pfos.db.models import Account, Transaction
from pfos.ledger.events import EventType
from pfos.ledger.journal import Entry, Posting, PostingStatus
from pfos.store import ledger as store

CLEARING_PREFIX = "Assets:Clearing:"


@dataclass
class Group:
    key: str  # counterparty key
    direction: str
    reason: str
    entry_ids: list[int] = field(default_factory=list)
    total_paise: int = 0
    first: date | None = None
    last: date | None = None
    accounts: set[str] = field(default_factory=set)
    samples: list[str] = field(default_factory=list)

    @property
    def gid(self) -> str:
        return f"{self.key}|{self.direction}"


@dataclass(frozen=True)
class Option:
    code: str
    label: str


def _live_entry_ids(s: Session) -> set[int]:
    reversed_ids = {r for (r,) in s.execute(select(EntryRow.reverses_id).where(EntryRow.reverses_id.is_not(None)))}
    return {i for (i,) in s.execute(select(EntryRow.id).where(EntryRow.reverses_id.is_(None)))} - reversed_ids


def waiting_groups(s: Session) -> list[Group]:
    """Live entries with one side in a clearing account, grouped by payee and direction, biggest first."""
    live = _live_entry_ids(s)
    q = (
        select(PostingRow.entry_id, PostingRow.memo, LedgerAccountRow.code)
        .join(LedgerAccountRow, LedgerAccountRow.id == PostingRow.account_id)
        .where(LedgerAccountRow.code.like(f"{CLEARING_PREFIX}%"))
    )
    groups: dict[tuple[str, str], Group] = {}
    for entry_id, memo, _code in s.execute(q).tuples():
        if entry_id not in live or not memo.startswith("v0:"):
            continue
        tid = int(memo[3:].split(" ", 1)[0])
        t = s.get(Transaction, tid)
        if t is None:
            continue
        reason = memo.split("|", 1)[1].strip() if "|" in memo else "waiting"
        g = groups.setdefault(
            (t.counterparty_key or "", t.direction), Group(t.counterparty_key or "", t.direction, reason)
        )
        g.entry_ids.append(entry_id)
        g.total_paise += t.amount_paise
        g.first = t.date if g.first is None else min(g.first, t.date)
        g.last = t.date if g.last is None else max(g.last, t.date)
        acct = s.get(Account, t.account_id)
        if acct is not None:
            g.accounts.add(acct.name)
        if len(g.samples) < 3:
            g.samples.append(t.raw_narration or "")
    return sorted(groups.values(), key=lambda g: -g.total_paise)


def options(s: Session, g: Group) -> list[Option]:
    """Sensible answers for a group, depending on why it waits and which way the money went."""
    opts: list[Option] = []
    if "investment" in g.reason or "platform" in g.reason:
        for p in ("INDmoney", "INDmoneyUS", "CoinDCX", "Bonds"):
            opts.append(Option(f"Assets:Invest:Wallet:{p}", f"Platform: {p}"))
    if "card" in g.reason:
        for a in s.scalars(select(LedgerAccountRow).where(LedgerAccountRow.code.like("Liabilities:Card:%"))):
            opts.append(Option(a.code, f"Card: {a.name}"))
    key = g.key or "unknown"
    opts.append(Option("Assets:OtherAccounts", "My own account that is not in the app"))
    if g.direction == "out":
        opts.append(Option(f"Assets:Receivable:{key}", "Money I lent to this person"))
        opts.append(Option(f"Liabilities:Payable:{key}", "Paying back money I borrowed from this person"))
    else:
        opts.append(Option(f"Assets:Receivable:{key}", "This person paying back money I lent"))
        opts.append(Option(f"Liabilities:Payable:{key}", "Money I borrowed from this person"))
    kind = "expense" if g.direction == "out" else "income"
    for a in s.scalars(
        select(LedgerAccountRow)
        .where(LedgerAccountRow.type == kind, LedgerAccountRow.legacy_category_id.is_not(None))
        .order_by(LedgerAccountRow.code)
    ):
        opts.append(Option(a.code, ("Spending: " if kind == "expense" else "Income: ") + a.code.split(":", 1)[1]))
    return opts


def rule_for(s: Session, key: str, direction: str) -> str | None:
    r = s.scalar(
        select(RoutingRuleRow).where(RoutingRuleRow.counterparty_key == key, RoutingRuleRow.direction == direction)
    )
    return r.target_code if r else None


def answer(s: Session, key: str, direction: str, target_code: str, label: str = "", *, remember: bool = True) -> int:
    """Apply the owner's answer to every waiting entry of this payee; returns how many were corrected."""
    store.ensure_account(s, target_code)
    if remember:
        rule = s.scalar(
            select(RoutingRuleRow).where(RoutingRuleRow.counterparty_key == key, RoutingRuleRow.direction == direction)
        )
        if rule is None:
            s.add(RoutingRuleRow(counterparty_key=key, direction=direction, target_code=target_code, label=label))
        else:
            rule.target_code, rule.label = target_code, label
    group = next((g for g in waiting_groups(s) if (g.key, g.direction) == (key, direction)), None)
    if group is None:
        return 0
    today = date.today()
    n = 0
    for entry_id in group.entry_ids:
        row = s.get(EntryRow, entry_id)
        assert row is not None
        codes = dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.code)).tuples().all())
        old_postings = list(row.postings)
        new_postings: list[Posting] = []
        for p in old_postings:
            code = codes[p.account_id]
            new_postings.append(
                Posting(
                    target_code if code.startswith(CLEARING_PREFIX) else code,
                    p.amount_paise,
                    PostingStatus(p.status),
                    p.statement_line_id,
                    p.currency,
                    p.foreign_amount_minor,
                    p.fx_rate_micro,
                    p.memo.split("|", 1)[0].strip() + f" | answered: {label or target_code}",
                )
            )
        store.reverse(s, entry_id, today, f"owner answered: {label or target_code}")
        for p in old_postings:  # the statement line now proves the corrected entry
            p.statement_line_id = None
        s.flush()
        store.save_entry(s, Entry(row.date, row.description, tuple(new_postings), source="answer"))
        n += 1
    store.record_event(
        s,
        EventType.TAGGED,
        f"payee:{key}|{direction}",
        {"target": target_code, "entries": str(n), "remember": str(remember)},
    )
    return n
