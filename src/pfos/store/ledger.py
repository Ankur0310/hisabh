"""Store for ledger entries, accounts and events.

Every write goes through a domain ``Entry``, so an unbalanced entry can never reach the
database. ``unbalanced_entries`` re-checks the rule in SQL for audits and tests.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import EntryRow, EventRow, LedgerAccountRow, PostingRow
from pfos.db.session import per_generation
from pfos.ledger.accounts import LedgerAccount, standard_chart, type_of
from pfos.ledger.events import EventType, reverse_entry
from pfos.ledger.journal import Entry, Posting, PostingStatus


def get_account(s: Session, code: str) -> LedgerAccountRow | None:
    return s.scalar(select(LedgerAccountRow).where(LedgerAccountRow.code == code))


def ensure_account(
    s: Session,
    code: str,
    name: str | None = None,
    currency: str = "INR",
    *,
    legacy_account_id: int | None = None,
    legacy_category_id: int | None = None,
    person_id: int | None = None,
) -> LedgerAccountRow:
    """Return the account for code, creating it and any missing parents."""
    existing = get_account(s, code)
    if existing is not None:
        return existing
    LedgerAccount(code, name or code, currency)  # validates the code
    parent_code = code.rsplit(":", 1)[0] if ":" in code else None
    parent = ensure_account(s, parent_code) if parent_code else None
    row = LedgerAccountRow(
        code=code,
        name=name or code.rsplit(":", 1)[-1],
        type=type_of(code).value,
        parent_id=parent.id if parent else None,
        currency=currency,
        legacy_account_id=legacy_account_id,
        legacy_category_id=legacy_category_id,
        person_id=person_id,
    )
    s.add(row)
    s.flush()
    return row


def seed_standard_chart(s: Session) -> int:
    """Create the standard accounts that do not exist yet. Idempotent; returns how many were added."""
    added = 0
    for acct in standard_chart():
        if get_account(s, acct.code) is None:
            ensure_account(s, acct.code, acct.name, acct.currency)
            added += 1
    return added


def record_event(s: Session, type_: EventType, subject: str, details: dict[str, str] | None = None) -> EventRow:
    row = EventRow(
        at=datetime.now(timezone.utc),
        type=type_.value,
        subject=subject,
        details_json=json.dumps(details or {}, sort_keys=True),
    )
    s.add(row)
    s.flush()
    return row


def save_entry(s: Session, entry: Entry, *, reverses_id: int | None = None) -> EntryRow:
    """Write a (necessarily balanced) entry and log an event."""
    row = EntryRow(date=entry.date, description=entry.description, source=entry.source, reverses_id=reverses_id)
    for p in entry.postings:
        acct = ensure_account(s, p.account)
        row.postings.append(
            PostingRow(
                account_id=acct.id,
                amount_paise=p.amount_paise,
                status=p.status.value,
                statement_line_id=p.statement_line_id,
                currency=p.currency,
                foreign_amount_minor=p.foreign_amount_minor,
                fx_rate_micro=p.fx_rate_micro,
                memo=p.memo,
            )
        )
    s.add(row)
    s.flush()
    record_event(s, EventType.ENTRY_CREATED, f"entry:{row.id}", {"source": entry.source, **entry.meta})
    return row


def load_entry(s: Session, entry_id: int) -> Entry:
    row = s.get(EntryRow, entry_id)
    if row is None:
        raise KeyError(f"No entry {entry_id}")
    codes = dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.code)).tuples().all())
    postings = tuple(
        Posting(
            codes[p.account_id],
            p.amount_paise,
            PostingStatus(p.status),
            p.statement_line_id,
            p.currency,
            p.foreign_amount_minor,
            p.fx_rate_micro,
            p.memo,
        )
        for p in row.postings
    )
    return Entry(row.date, row.description, postings, source=row.source)


def reverse(s: Session, entry_id: int, day: date, reason: str) -> EntryRow:
    """Undo an entry by adding its exact opposite. Nothing is deleted."""
    if s.scalar(select(EntryRow.id).where(EntryRow.reverses_id == entry_id)) is not None:
        raise ValueError(f"Entry {entry_id} is already reversed")
    original = load_entry(s, entry_id)
    undo = reverse_entry(original, day, reason)
    row = save_entry(s, undo, reverses_id=entry_id)
    record_event(s, EventType.ENTRY_REVERSED, f"entry:{entry_id}", {"reversal": str(row.id), "reason": reason})
    return row


def account_balances(s: Session, *, as_of: date | None = None, include_expected: bool = True) -> dict[str, int]:
    """Raw debit-positive balance per account code, straight from SQL."""
    q = (
        select(LedgerAccountRow.code, func.sum(PostingRow.amount_paise))
        .join(PostingRow, PostingRow.account_id == LedgerAccountRow.id)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .group_by(LedgerAccountRow.code)
    )
    if as_of is not None:
        q = q.where(EntryRow.date <= as_of)
    if not include_expected:
        q = q.where(PostingRow.status == PostingStatus.CONFIRMED.value)
    return {code: int(total) for code, total in s.execute(q).tuples().all()}


def unbalanced_entries(s: Session) -> list[int]:
    """Ids of entries whose postings do not sum to zero. Must always be empty."""
    q = select(PostingRow.entry_id).group_by(PostingRow.entry_id).having(func.sum(PostingRow.amount_paise) != 0)
    return list(s.scalars(q).all())


def repost_replacing(s: Session, entry_id: int, replace: dict[str, str], why: str) -> EntryRow:
    """Correct an entry the ledger way: exact reversal + a copy with some accounts replaced.

    The statement-line links move to the corrected entry (each line proves one live posting).
    """
    original = load_entry(s, entry_id)
    fixed = Entry(
        original.date,
        original.description,
        tuple(
            Posting(
                replace.get(p.account, p.account),
                p.amount_paise,
                p.status,
                p.statement_line_id,
                p.currency,
                p.foreign_amount_minor,
                p.fx_rate_micro,
                p.memo.split("|", 1)[0].strip() + f" | {why}",
            )
            for p in original.postings
        ),
        source="answer",
    )
    reverse(s, entry_id, date.today(), why)
    row = s.get(EntryRow, entry_id)
    assert row is not None
    for p in row.postings:
        p.statement_line_id = None
    s.flush()
    return save_entry(s, fixed)


@per_generation
def live_entry_ids(s: Session) -> set[int]:
    """Entries that are neither reversals nor reversed."""
    reversed_ids = {r for (r,) in s.execute(select(EntryRow.reverses_id).where(EntryRow.reverses_id.is_not(None)))}
    return {i for (i,) in s.execute(select(EntryRow.id).where(EntryRow.reverses_id.is_(None)))} - reversed_ids
