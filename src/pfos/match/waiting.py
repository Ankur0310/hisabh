"""Rows still waiting for their other side, grouped by payee, and the owner's answers.

An answer is applied the ledger way: each waiting entry gets an exact reversal plus a corrected
entry. Nothing is edited or deleted; only the statement-line link moves to the corrected entry.

Answering "transfer to my account X" looks for X's own statement line for the same money (opposite
amount, within a few days) and joins both into ONE transfer entry, so nothing is counted twice.
If X's statements start later, the money goes to history; if X's line is not found, it is parked as
"in transit to X" (never posted onto X directly, which would double count X's statement).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import (
    EntryRow,
    LedgerAccountRow,
    PostingRow,
    RoutingRuleRow,
    StatementLineRow,
    WaitingAnswerRow,
)
from pfos.db.models import Account, ImportFile, Transaction
from pfos.ledger.events import EventType
from pfos.ledger.journal import Entry, Posting, PostingStatus
from pfos.match.funding import BEFORE_BANK
from pfos.store import ledger as store

CLEARING_PREFIX = "Assets:Clearing:"
IN_TRANSIT_PREFIX = "Assets:InTransit:"
TRANSFER = "transfer:"  # answer prefix: "transfer:<ledger account code>"
PAIR_DAYS = 4


@dataclass(frozen=True)
class Row:
    entry_id: int
    date: date
    account: str
    amount_paise: int  # + money in, - money out (on the statement's account)
    text: str
    reference: str


@dataclass
class Group:
    key: str  # counterparty key
    direction: str
    reason: str
    rows: list[Row] = field(default_factory=list)

    @property
    def entry_ids(self) -> list[int]:
        return [r.entry_id for r in self.rows]

    @property
    def total_paise(self) -> int:
        return sum(abs(r.amount_paise) for r in self.rows)

    @property
    def first(self) -> date:
        return min(r.date for r in self.rows)

    @property
    def last(self) -> date:
        return max(r.date for r in self.rows)

    @property
    def accounts(self) -> list[str]:
        return sorted({r.account for r in self.rows})

    @property
    def samples(self) -> list[str]:
        return [r.text for r in self.rows[:3]]


@dataclass(frozen=True)
class Option:
    code: str
    label: str
    group: str


def _live_entry_ids(s: Session) -> set[int]:
    reversed_ids = {r for (r,) in s.execute(select(EntryRow.reverses_id).where(EntryRow.reverses_id.is_not(None)))}
    return {i for (i,) in s.execute(select(EntryRow.id).where(EntryRow.reverses_id.is_(None)))} - reversed_ids


def waiting_groups(s: Session) -> list[Group]:
    """Live entries with one side in a clearing account, grouped by payee and direction, biggest first."""
    live = _live_entry_ids(s)
    q = (
        select(PostingRow.entry_id, PostingRow.memo)
        .join(LedgerAccountRow, LedgerAccountRow.id == PostingRow.account_id)
        .where(LedgerAccountRow.code.like(f"{CLEARING_PREFIX}%"))
    )
    groups: dict[tuple[str, str], Group] = {}
    for entry_id, memo in s.execute(q).tuples():
        if entry_id not in live or not memo.startswith("v0:"):
            continue
        t = s.get(Transaction, int(memo[3:].split(" ", 1)[0]))
        if t is None:
            continue
        reason = memo.split("|", 1)[1].strip() if "|" in memo else "waiting"
        key = (t.counterparty_key or "", t.direction)
        g = groups.setdefault(key, Group(key[0], key[1], reason))
        acct = s.get(Account, t.account_id)
        g.rows.append(
            Row(
                entry_id,
                t.date,
                acct.name if acct else "",
                t.amount_paise if t.direction == "in" else -t.amount_paise,
                t.raw_narration or "",
                t.reference or "",
            )
        )
    for g in groups.values():
        g.rows.sort(key=lambda r: (r.date, r.entry_id))
    return sorted(groups.values(), key=lambda g: -g.total_paise)


def options(s: Session, g: Group) -> list[Option]:
    """Answers for a group, grouped for the dropdown, depending on why it waits and which way money went."""
    out_ = g.direction == "out"
    opts: list[Option] = []
    mine = list(
        s.scalars(
            select(LedgerAccountRow)
            .where(LedgerAccountRow.legacy_account_id.is_not(None))
            .order_by(LedgerAccountRow.code)
        )
    )
    for a in mine:
        if a.name in g.accounts:
            continue
        if a.code.startswith("Liabilities:Loan:"):
            if out_:  # interest and principal are worked out when the ledger is built
                opts.append(Option(a.code, f"EMI or payment for my {a.name}", "Loans"))
            continue
        opts.append(
            Option(
                TRANSFER + a.code,
                ("Transfer to my " if out_ else "Transfer from my ") + a.name,
                "My accounts in the app",
            )
        )
    opts.append(Option("Assets:OtherAccounts", "My own account that is NOT in the app", "My accounts in the app"))
    for p in ("INDmoney", "INDmoneyUS", "CoinDCX", "Bonds"):
        opts.append(Option(f"Assets:Invest:Wallet:{p}", f"{p} (top-up or withdrawal)", "Investment platforms"))
    key = g.key or "unknown"
    if out_:
        opts.append(Option(f"Assets:Receivable:{key}", "Money I lent to this person", "People"))
        opts.append(Option(f"Liabilities:Payable:{key}", "Paying back money I borrowed from this person", "People"))
    else:
        opts.append(Option(f"Assets:Receivable:{key}", "This person paying back money I lent", "People"))
        opts.append(Option(f"Liabilities:Payable:{key}", "Money I borrowed from this person", "People"))
    kind = "expense" if out_ else "income"
    word = "Spending" if out_ else "Income"
    for a in s.scalars(
        select(LedgerAccountRow)
        .where(LedgerAccountRow.type == kind, LedgerAccountRow.legacy_category_id.is_not(None))
        .order_by(LedgerAccountRow.code)
    ):
        parts = [re.sub(r" #\d+$", "", x) for x in a.code.split(":")[1:]]  # drop Expenses/Income and "#id" tags
        top = parts[0]
        label = " › ".join(parts[1:]) if len(parts) > 1 else f"{top} (general)"
        opts.append(Option(a.code, label, f"{word}: {top}"))
    return opts


def rule_for(s: Session, key: str, direction: str) -> str | None:
    r = s.scalar(
        select(RoutingRuleRow).where(RoutingRuleRow.counterparty_key == key, RoutingRuleRow.direction == direction)
    )
    return r.target_code if r else None


def first_statement_date(s: Session, ledger_code: str) -> date | None:
    acct = s.scalar(select(LedgerAccountRow).where(LedgerAccountRow.code == ledger_code))
    if acct is None or acct.legacy_account_id is None:
        return None
    return s.scalar(
        select(func.min(ImportFile.period_from)).where(
            ImportFile.account_id == acct.legacy_account_id, ImportFile.status == "committed"
        )
    )


def _codes(s: Session) -> dict[int, str]:
    return dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.code)).tuples().all())


def _repost(s: Session, entry_ids: list[int], lines: list[PostingRow], day: date, description: str, why: str) -> None:
    """Reverse entries and post one corrected entry made of the given (statement-proved) posting rows."""
    codes = _codes(s)
    new = tuple(
        Posting(
            codes[p.account_id],
            p.amount_paise,
            PostingStatus(p.status),
            p.statement_line_id,
            p.currency,
            p.foreign_amount_minor,
            p.fx_rate_micro,
            p.memo.split("|", 1)[0].strip() + f" | {why}",
        )
        for p in lines
    )
    today = date.today()
    for eid in entry_ids:
        store.reverse(s, eid, today, why)
        for p in s.get(EntryRow, eid).postings:  # type: ignore[union-attr]
            p.statement_line_id = None  # the statement line now proves the corrected entry
    s.flush()
    store.save_entry(s, Entry(day, description, new, source="answer"))


def _main_and_other(s: Session, entry_id: int) -> tuple[EntryRow, PostingRow, PostingRow]:
    row = s.get(EntryRow, entry_id)
    assert row is not None and len(row.postings) == 2
    codes = _codes(s)
    a, b = row.postings
    waiting_side = (CLEARING_PREFIX, IN_TRANSIT_PREFIX)
    main, other = (b, a) if codes[a.account_id].startswith(waiting_side) else (a, b)
    return row, main, other


def _find_counterpart(s: Session, entry_id: int, target_code: str) -> int | None:
    """A live entry on target_code for the same money, the other way round, within PAIR_DAYS, still waiting."""
    row, main, _ = _main_and_other(s, entry_id)
    target = s.scalar(select(LedgerAccountRow).where(LedgerAccountRow.code == target_code))
    if target is None:
        return None
    live = _live_entry_ids(s)
    codes = _codes(s)
    q = (
        select(PostingRow.entry_id, EntryRow.date)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .where(
            PostingRow.account_id == target.id,
            PostingRow.amount_paise == -main.amount_paise,
            EntryRow.date.between(row.date - timedelta(days=PAIR_DAYS), row.date + timedelta(days=PAIR_DAYS)),
        )
    )
    best: tuple[int, int] | None = None
    for eid, day in s.execute(q).tuples():
        if eid == entry_id or eid not in live:
            continue
        cand = s.get(EntryRow, eid)
        if cand is None or len(cand.postings) != 2:
            continue
        if not any(codes[p.account_id].startswith((CLEARING_PREFIX, IN_TRANSIT_PREFIX)) for p in cand.postings):
            continue  # already explained: never steal a line that has its own answer
        gap = abs((day - row.date).days)
        if best is None or gap < best[1]:
            best = (eid, gap)
    return best[0] if best else None


def transfer(s: Session, entry_id: int, target_code: str) -> str:
    """Make a waiting entry a transfer to/from one of my accounts. Returns what happened."""
    row, main, other = _main_and_other(s, entry_id)
    counterpart = _find_counterpart(s, entry_id, target_code)
    name = target_code.rsplit(":", 1)[-1]
    if counterpart is not None:
        _, cmain, _ = _main_and_other(s, counterpart)
        _repost(s, [entry_id, counterpart], [main, cmain], row.date, row.description, f"transfer joined with {name}")
        return "joined"
    first = first_statement_date(s, target_code)
    dest = BEFORE_BANK if first is not None and row.date < first else IN_TRANSIT_PREFIX + name
    store.ensure_account(s, dest)
    moved = PostingRow(
        account_id=store.ensure_account(s, dest).id,
        amount_paise=other.amount_paise,
        status=other.status,
        memo=other.memo,
        currency=other.currency,
    )
    why = (
        f"transfer {name}: before its statements"
        if dest == BEFORE_BANK
        else f"transfer to {name}: its line not found yet"
    )
    _repost(s, [entry_id], [main, moved], row.date, row.description, why)
    return "history" if dest == BEFORE_BANK else "in transit"


def answer(
    s: Session,
    key: str,
    direction: str,
    target_code: str,
    label: str = "",
    *,
    remember: bool = True,
    entry_ids: list[int] | None = None,
) -> dict[str, int]:
    """Apply the owner's answer to a payee's waiting entries (or only the ticked ones).

    Remembering is only for answers covering the whole group; a one-off answer for ticked rows is not
    turned into a rule. Returns counts of what happened.
    """
    group = next((g for g in waiting_groups(s) if (g.key, g.direction) == (key, direction)), None)
    if group is None:
        return {}
    chosen = [e for e in group.entry_ids if entry_ids is None or e in set(entry_ids)]
    whole = len(chosen) == len(group.entry_ids)
    if remember and whole:
        rule = s.scalar(
            select(RoutingRuleRow).where(RoutingRuleRow.counterparty_key == key, RoutingRuleRow.direction == direction)
        )
        if rule is None:
            s.add(RoutingRuleRow(counterparty_key=key, direction=direction, target_code=target_code, label=label))
        else:
            rule.target_code, rule.label = target_code, label
    done: dict[str, int] = {}
    for eid in chosen:
        if not (remember and whole):  # a rule replays the rest; a one-off answer is kept by its line
            _keep_one_off(s, eid, target_code, label)
        outcome = _apply(s, eid, target_code, label)
        done[outcome] = done.get(outcome, 0) + 1
    store.record_event(
        s,
        EventType.TAGGED,
        f"payee:{key}|{direction}",
        {"target": target_code, "rows": str(len(chosen)), "remember": str(remember and whole)},
    )
    return done


def _apply(s: Session, eid: int, target_code: str, label: str) -> str:
    """Give one waiting entry its other side. Returns what happened."""
    if target_code.startswith(TRANSFER):
        return transfer(s, eid, target_code[len(TRANSFER) :])
    row, main, other = _main_and_other(s, eid)
    moved = PostingRow(
        account_id=store.ensure_account(s, target_code).id,
        amount_paise=other.amount_paise,
        status=other.status,
        memo=other.memo,
        currency=other.currency,
    )
    _repost(s, [eid], [main, moved], row.date, row.description, f"answered: {label or target_code}")
    return "moved"


def _line_fp(s: Session, entry_id: int) -> str | None:
    q = (
        select(StatementLineRow.fingerprint)
        .join(PostingRow, PostingRow.statement_line_id == StatementLineRow.id)
        .where(PostingRow.entry_id == entry_id)
    )
    return s.scalar(q)


def _keep_one_off(s: Session, entry_id: int, target_code: str, label: str) -> None:
    fp = _line_fp(s, entry_id)
    if not fp:
        return
    row = s.scalar(select(WaitingAnswerRow).where(WaitingAnswerRow.line_fp == fp))
    if row is None:
        s.add(WaitingAnswerRow(line_fp=fp, target_code=target_code, label=label))
    else:
        row.target_code, row.label = target_code, label


def replay(s: Session) -> int:
    """Re-apply one-off answers after a rebuild, to rows that are still waiting. Returns how many."""
    live = _live_entry_ids(s)
    codes = _codes(s)
    n = 0
    for a in s.scalars(select(WaitingAnswerRow).order_by(WaitingAnswerRow.id)):
        q = (
            select(PostingRow.entry_id)
            .join(StatementLineRow, StatementLineRow.id == PostingRow.statement_line_id)
            .where(StatementLineRow.fingerprint == a.line_fp)
        )
        eid = next((e for (e,) in s.execute(q).all() if e in live), None)
        if eid is None:
            continue
        entry = s.get(EntryRow, eid)
        if entry is None or len(entry.postings) != 2:
            continue
        if not any(codes[p.account_id].startswith(CLEARING_PREFIX) for p in entry.postings):
            continue  # explained some other way since (a rule, a transfer pair)
        _apply(s, eid, a.target_code, a.label)
        live = _live_entry_ids(s)
        codes = _codes(s)
        n += 1
    return n
