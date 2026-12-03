"""Keep the ledger in step with the statement rows.

Today, Money, People and the Inbox read the ledger. Imports, undoing an import, category answers and
edits change the statement rows (the V0 tables) instead. The ledger is derived from those rows plus
the owner's saved answers (payee rules, one-off answers, bill shares, people), so when the rows
change it is rebuilt from scratch and every answer is replayed. Rebuilding twice gives the same
ledger, so this is safe to run whenever it is unsure.

Staleness is checked by a fingerprint of everything the conversion reads. A database whose ledger
was built before this module existed is adopted as it is, unless some statement rows are missing
from it, in which case it is rebuilt.
"""

from __future__ import annotations

import hashlib
import logging
import threading

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import (
    EntryRow,
    LoanEventRow,
    LoanRow,
    ObligationRow,
    PostingRow,
    RoutingRuleRow,
    SettlementRow,
    SplitRow,
    SplitShareRow,
    StatementLineRow,
    WaitingAnswerRow,
)
from pfos.db.models import Account, Category, ImportFile, Setting, Transaction
from pfos.legacy import v0

KEY = "ledger_inputs"
DERIVED = (SettlementRow, ObligationRow, SplitShareRow, SplitRow, PostingRow, EntryRow, StatementLineRow)
_lock = threading.Lock()
log = logging.getLogger(__name__)

_INPUTS = (
    select(
        Transaction.id,
        Transaction.account_id,
        Transaction.date,
        Transaction.amount_paise,
        Transaction.direction,
        Transaction.txn_type,
        Transaction.category_id,
        Transaction.transfer_group_id,
        Transaction.counterparty_key,
        Transaction.counterparty_name,
        Transaction.tag_source,
        Transaction.import_id,
        Transaction.fingerprint,
        Transaction.raw_narration,
        Transaction.description,
    ).order_by(Transaction.id),
    select(
        Account.id,
        Account.name,
        Account.kind,
        Account.source_parser,
        Account.opening_balance_paise,
        Account.opening_date,
        Account.currency,
    ).order_by(Account.id),
    select(Category.id, Category.name, Category.parent_id, Category.kind).order_by(Category.id),
    select(ImportFile.id, ImportFile.account_id, ImportFile.status, ImportFile.period_from).order_by(ImportFile.id),
    select(Setting.key, Setting.value)
    .where(Setting.key.like("fx:%") | (Setting.key == "owner_full_name"))
    .order_by(Setting.key),
    select(RoutingRuleRow.counterparty_key, RoutingRuleRow.direction, RoutingRuleRow.target_code).order_by(
        RoutingRuleRow.counterparty_key, RoutingRuleRow.direction
    ),
    select(WaitingAnswerRow.line_fp, WaitingAnswerRow.target_code).order_by(WaitingAnswerRow.line_fp),
    select(LoanRow.account_id, LoanRow.ref_digits, LoanRow.rate_bp, LoanRow.emi_paise).order_by(LoanRow.account_id),
    select(
        LoanEventRow.id, LoanEventRow.account_id, LoanEventRow.on_date, LoanEventRow.kind, LoanEventRow.value
    ).order_by(LoanEventRow.id),
)


def signature(s: Session) -> str:
    """A fingerprint of every input the ledger is built from."""
    h = hashlib.sha256()
    for q in _INPUTS:
        h.update(b"|")
        for row in s.execute(q):
            h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def has_ledger(s: Session) -> bool:
    return bool(s.scalar(select(func.count()).select_from(EntryRow)))


def rebuild(s: Session) -> v0.Report:
    """Throw away the derived ledger and build it again from the statement rows and saved answers."""
    for table in DERIVED:
        s.execute(delete(table))
    s.flush()
    return v0.convert(s)


def _store(s: Session, sig: str) -> None:
    row = s.get(Setting, KEY)
    if row is None:
        s.add(Setting(key=KEY, value=sig))
    else:
        row.value = sig


def _from_before_the_ledger(s: Session) -> bool:
    """Statement rows but no ledger, outside the setup pages (which build the ledger at their end): an install
    from before the ledger, upgraded, or a phone whose rows came from the laptop by sync."""
    from pfos.db.models import Transaction

    step = s.get(Setting, "onboarding")
    # no setup ever (an upgraded install), or setup finished without building it (a phone that got its statement
    # rows by syncing with the laptop instead of going through the import pages)
    return (step is None or not step.value or step.value == "finished") and bool(
        s.scalar(select(func.count()).select_from(Transaction))
    )


def ensure_fresh(s: Session) -> bool:
    """Rebuild the ledger if the statement rows changed since it was built. Returns True if it did.

    A database with no ledger yet is left alone while setup is running (setup builds it at its end). An install
    from before the ledger gets it built once, after a backup (People, Money and the Inbox read from it).
    """
    with _lock:
        if not has_ledger(s):
            if not _from_before_the_ledger(s):
                return False
            from pfos.services.backup import make_backup

            try:
                make_backup("before-building-the-ledger")
            except Exception:  # noqa: BLE001 — no backup, no change; it tries again on the next page
                return False
        sig = signature(s)
        row = s.get(Setting, KEY)
        if row is not None and row.value == sig:
            return False
        if row is None:
            total, converted = v0.legacy_rows_converted(s)
            if total == converted:  # built before this module, and nothing is missing: adopt it
                _store(s, sig)
                return False
        rebuild(s)
        s.flush()
        _store(s, signature(s))
        from pfos.views import inbox

        inbox.forget()
        return True
