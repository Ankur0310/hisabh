"""Bank SMS → lines on the phone, until the statement arrives.

- A payment SMS becomes a line on the account whose last digits it names, sorted by the same rules as a
  statement line. Its fingerprint starts with "sms:", which is how every screen tells it apart.
- An SMS whose payment is already on an imported statement is skipped; an SMS seen before is skipped.
- When a statement is imported (on the laptop or the phone), each statement row takes the place of its SMS line:
  same account, same direction and amount, within a few days (and the same UPI reference when both have one).
  If you had answered the SMS line, your answer moves to the statement row.
- SMS lines are ordinary lines, so they sync to the laptop like everything else. The SMS text stays on the
  phone: only what was read from it (amount, payee, reference) is kept.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from pfos.db.models import Account, Setting, Transaction, TransactionSplit
from pfos.importers.base import ParsedRow
from pfos.sms.parse import SmsPayment, parse

PREFIX = "sms:"
REF_DIGITS = re.compile(r"\d{9,16}")
NEAR_DAYS = 3  # an SMS and its statement row: the statement may post a day or two later
ON = "sms_on"
LAST_READ = "sms_last_read"  # time of the newest SMS read (ms since 1970, as Android gives it)
NO_ACCOUNT = "sms_no_account"  # {last digits: {"sender", "count", "last"}}: payments for accounts not added


@dataclass
class Result:
    added: int = 0
    seen: int = 0  # read before
    on_statement: int = 0  # already on an imported statement
    not_payment: int = 0
    no_account: int = 0
    unreadable: int = 0  # an SMS that broke the reader: skipped, so the others still count
    error: str = ""  # the first such error (its kind, never the SMS text)
    newest_ms: int = 0
    lines: list[int] = field(default_factory=list)
    # SMS that mention money but weren't added, with why: to check nothing real is missed (shown once, not kept)
    skipped: list[dict[str, Any]] = field(default_factory=list)


MONEY_HINT = re.compile(r"(rs\.?|inr|₹)\s*\d|\b(debited|credited|spent|withdrawn|a/?c|card)\b", re.I)
KEEP_SKIPPED = 200


def _skip(res: Result, sender: str, body: str, at_ms: int, why: str) -> None:
    if len(res.skipped) < KEEP_SKIPPED and MONEY_HINT.search(body):
        res.skipped.append({"sender": sender, "text": body[:300], "at": at_ms, "why": why})


def is_sms(t: Transaction) -> bool:
    return (t.fingerprint or "").startswith(PREFIX)


def fingerprint(sender: str, body: str, at_ms: int) -> str:
    return PREFIX + hashlib.sha256(f"{sender}\n{at_ms}\n{body}".encode()).hexdigest()[:56]


def _setting(s, key: str, default: str = "") -> str:
    row = s.get(Setting, key)
    return row.value if row else default


def _put(s, key: str, value: str) -> None:
    row = s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))


def _account(accounts: list[Account], p: SmsPayment) -> Account | None:
    """The one account these digits name (a card SMS prefers a card account)."""
    if len(p.last4) < 3:
        return None
    hits = [a for a in accounts if a.last4 and (a.last4.endswith(p.last4) or p.last4.endswith(a.last4))]
    if len(hits) > 1:
        hits = [a for a in hits if (a.kind == "credit_card") == p.card] or hits
    return hits[0] if len(hits) == 1 else None


def narration(p: SmsPayment) -> str:
    """A statement-like line, so the counterparty reader and the rules treat it like the statement row."""
    if p.card and not p.vpa:
        return p.payee or "Card payment"
    side = "DR" if p.direction == "out" else "CR"
    return f"UPI/{side}/{p.reference or '-'}/{p.payee or p.vpa or 'UPI'}/SMS/{p.vpa}"


def _near(s, account_id: int, direction: str, amount: int, on, sms: bool) -> list[Transaction]:
    q = select(Transaction).where(
        Transaction.account_id == account_id,
        Transaction.direction == direction,
        Transaction.amount_paise == amount,
        Transaction.date >= on - timedelta(days=NEAR_DAYS),
        Transaction.date <= on + timedelta(days=NEAR_DAYS),
    )
    q = (
        q.where(Transaction.fingerprint.like(PREFIX + "%"))
        if sms
        else q.where((Transaction.fingerprint.is_(None)) | (~Transaction.fingerprint.like(PREFIX + "%")))
    )
    return list(s.scalars(q))


def _mentions(t: Transaction, ref: str) -> bool:
    return bool(ref) and (ref in (t.reference or "") or ref in (t.raw_narration or ""))


def _has_refs(t: Transaction) -> bool:
    """Whether a statement row carries reference numbers (UPI / IMPS refs) to compare an SMS with."""
    return bool(t.reference) or bool(REF_DIGITS.search(t.raw_narration or ""))


def _same(statement: Transaction, sms_ref: str) -> bool:
    """Could this statement row be the SMS's payment? A different reference says no."""
    return not sms_ref or not _has_refs(statement) or _mentions(statement, sms_ref)


def _on_statement(s, acct: Account, p: SmsPayment) -> bool:
    rows = [t for t in _near(s, acct.id, p.direction, p.amount_paise, p.on, sms=False) if t.import_id is not None]
    return any(_same(t, p.reference) for t in rows)


def take(s, messages: list[dict[str, Any]]) -> Result:
    """Read messages ({"sender", "body", "at": ms since 1970}) and add the bank payments in them."""
    from pfos.parakh.record import record
    from pfos.services import imports
    from pfos.tagging import learned

    res = Result()
    accounts = list(s.scalars(select(Account).where(Account.is_archived.is_(False))))
    no_account = json.loads(_setting(s, NO_ACCOUNT, "{}") or "{}")
    cats, aliases, rmap = imports._categories(s), imports._aliases(), learned.rules_map(s)
    decided: list[Any] = []  # (line, decision, category id)

    def when(m: dict[str, Any]) -> int:
        try:
            return int(m.get("at") or 0)
        except (TypeError, ValueError):
            return 0

    for m in sorted(messages, key=when):
        try:
            with s.begin_nested():
                _take_one(s, m, res, accounts, no_account, cats, aliases, rmap, decided)
        except Exception as e:  # noqa: BLE001 - one odd SMS must not stop the rest
            res.unreadable += 1
            res.error = res.error or f"{type(e).__name__}: {str(e)[:120]}"
            _skip(res, str(m.get("sender") or ""), str(m.get("body") or ""), when(m), "The reader broke on it")
    s.flush()
    for t, c, cat_id in decided:
        record(s, t, c, cat_id)
        res.lines.append(t.id)
    _put(s, NO_ACCOUNT, json.dumps(no_account))
    if res.newest_ms:
        _put(s, LAST_READ, str(max(res.newest_ms, int(_setting(s, LAST_READ, "0") or 0))))
    return res


def _take_one(s, m, res: Result, accounts, no_account, cats, aliases, rmap, decided) -> None:
    from pfos.services import imports

    sender, body, at_ms = str(m.get("sender") or ""), str(m.get("body") or ""), int(m.get("at") or 0)
    res.newest_ms = max(res.newest_ms, at_ms)
    fp = fingerprint(sender, body, at_ms)
    if s.scalar(select(Transaction.id).where(Transaction.fingerprint == fp)):
        res.seen += 1
        return
    p = parse(sender, body, datetime.fromtimestamp(at_ms / 1000))
    if p is None:
        res.not_payment += 1
        _skip(res, sender, body, at_ms, "Not read as a payment")
        return
    acct = _account(accounts, p)
    if acct is None:
        res.no_account += 1
        _skip(res, sender, body, at_ms, f"No account ending {p.last4}" if p.last4 else "No account digits in it")
        if p.last4:
            n = no_account.get(p.last4, {})
            no_account[p.last4] = {"sender": sender, "count": int(n.get("count", 0)) + 1, "last": p.on.isoformat()}
        return
    if p.on < acct.opening_date or _on_statement(s, acct, p):
        res.on_statement += 1
        return
    row = ParsedRow(date=p.on, amount_paise=p.amount_paise, direction=p.direction, narration=narration(p),
                    balance_paise=p.balance_paise, reference=p.reference)  # fmt: skip
    t, c, cat_id = imports.new_row(s, acct, row, fp, cats, aliases, rmap, None)
    t.payment_method = "card" if p.card and not p.vpa else "upi"
    t.note = f"From SMS ({sender}). {t.note}"
    s.add(t)
    decided.append((t, c, cat_id))
    res.added += 1


def replace_with_statement_row(s, t: Transaction) -> Transaction | None:
    """A statement row is being added: the SMS line for the same payment gives way to it (your answer moves)."""
    near = [x for x in _near(s, t.account_id, t.direction, t.amount_paise, t.date, sms=True) if _same(t, x.reference)]
    if not near:
        return None
    sms = min(near, key=lambda x: (not _mentions(t, x.reference), abs((x.date - t.date).days)))
    if sms.tag_source == "manual":  # you answered the SMS line: the statement row keeps your answer
        t.txn_type, t.category_id, t.description = sms.txn_type, sms.category_id, sms.description
        t.tag_source, t.review_status, t.tag_confidence = "manual", "reviewed", None
        t.note = "Answered on its SMS. " + t.note
        t.splits = [TransactionSplit(category_id=x.category_id, amount_paise=x.amount_paise) for x in sms.splits]
        t.tags = list(sms.tags)
    s.delete(sms)
    s.flush()
    return sms


def state(s) -> dict[str, Any]:
    rows = list(s.scalars(select(Transaction).where(Transaction.fingerprint.like(PREFIX + "%"))))
    return {
        "on": _setting(s, ON) == "1",
        "lastRead": int(_setting(s, LAST_READ, "0") or 0),
        "lines": len(rows),
        "noAccount": [
            {"digits": k, **v}
            for k, v in sorted(json.loads(_setting(s, NO_ACCOUNT, "{}") or "{}").items(), key=lambda kv: kv[1]["last"])
        ][::-1],
    }
