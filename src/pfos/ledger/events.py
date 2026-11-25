"""Append-only history. Nothing is edited or deleted; undo adds a reversing event and entry."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from pfos.ledger.journal import Entry, Posting


class EventType(str, Enum):
    STATEMENT_IMPORTED = "statement_imported"
    ENTRY_CREATED = "entry_created"
    ENTRY_REVERSED = "entry_reversed"
    TAGGED = "tagged"
    SPLIT_CREATED = "split_created"
    SETTLED = "settled"
    WRITTEN_OFF = "written_off"
    PERSON_MERGED = "person_merged"
    ALIAS_LINKED = "alias_linked"
    IMPORT_UNDONE = "import_undone"


@dataclass(frozen=True)
class Event:
    type: EventType
    subject: str  # e.g. "entry:42", "obligation:7", "import:3"
    at: datetime
    details: dict[str, str] = field(default_factory=dict)


def reverse_entry(original: Entry, day: date, reason: str) -> Entry:
    """An entry that cancels original exactly (same accounts, opposite signs)."""
    return Entry(
        day,
        f"Reversal: {original.description} ({reason})",
        tuple(
            Posting(
                p.account,
                -p.amount_paise,
                p.status,
                None,
                p.currency,
                -p.foreign_amount_minor if p.foreign_amount_minor is not None else None,
                p.fx_rate_micro,
                "reversal",
            )
            for p in original.postings
        ),
        source="system",
    )
