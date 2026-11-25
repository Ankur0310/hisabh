"""Double-entry ledger core.

Pure domain code: no database, web or AI imports. Every money event is an Entry whose
Postings add up to exactly zero paise. Balances, splits, obligations and settlements are
all built from that one rule.
"""

from pfos.ledger.accounts import AccountType, LedgerAccount, standard_chart
from pfos.ledger.events import Event, EventType, reverse_entry
from pfos.ledger.journal import Entry, Posting, PostingStatus, UnbalancedEntryError, balances
from pfos.ledger.obligations import Direction, Obligation, ObligationKind, ObligationStatus, apply_payment
from pfos.ledger.people import Alias, AliasKind, Person, match_person
from pfos.ledger.splits import Share, SplitMethod, allocate, split_bill_entry

__all__ = [
    "AccountType",
    "Alias",
    "AliasKind",
    "Direction",
    "Entry",
    "Event",
    "EventType",
    "LedgerAccount",
    "Obligation",
    "ObligationKind",
    "ObligationStatus",
    "Person",
    "Posting",
    "PostingStatus",
    "Share",
    "SplitMethod",
    "UnbalancedEntryError",
    "allocate",
    "apply_payment",
    "balances",
    "match_person",
    "reverse_entry",
    "split_bill_entry",
    "standard_chart",
]
