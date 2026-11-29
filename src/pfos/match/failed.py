"""Failed payments: money that left an account and came straight back (a failed UPI or IMPS, a returned
NEFT, a card purchase reversed). Neither line is spending or income: both are marked "failed" and
count for nothing except the account's balance, which they leave as it was.

A pair is two lines on the same account for the same amount: one out, then one in within 10 days
whose text says it came back (REV, REVERSAL, RET, RETURN, FAILED, DECLINED...). It is sure when both
lines carry the same reference number (UPI and IMPS print one): then a newly imported pair is marked
by itself, unless the owner had already tagged either line. Anything else (less sure, the owner's
own tags, rows from before this check existed) becomes a question in the Inbox. A "No" is remembered.

A refund of a real purchase ("REFUND") is not a failed payment: it stays a refund.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfos import settings_store
from pfos.db.models import Account, Transaction

MAX_DAYS = 10
CAME_BACK = re.compile(
    r"(?<![A-Z])(REV|RVSL|REVSL|REVERSAL|REVERSED|RET|RTN|RETURN|RETURNED|FAILED|FAILURE|FAIL|DECLINED|CHARGEBACK|CHGBK)"
    r"(?![A-Z])",
    re.I,
)
OWNER_TAGS = {"manual", "reviewed", "learned_rule"}  # the owner's own decisions: asked, never changed silently
DECLINED_KEY = "failed_declined"
TAG = "failed_pair"


@dataclass(frozen=True)
class Pair:
    out_id: int
    in_id: int
    account: str
    amount_paise: int
    out_date: date
    in_date: date
    out_text: str
    in_text: str
    sure: bool  # the same reference number on both lines
    owner_tagged: bool

    @property
    def key(self) -> str:
        return f"{self.out_id}:{self.in_id}"


def refs(text: str) -> set[str]:
    """Reference numbers in a line: runs of 9 or more digits (UPI RRNs have 12)."""
    return set(re.findall(r"\d{9,}", text or ""))


def find(s: Session) -> list[Pair]:
    """Every out-then-back pair not yet marked, best match per returning line."""
    names = dict(s.execute(select(Account.id, Account.name)).tuples().all())
    rows = list(
        s.scalars(
            select(Transaction)
            .where(Transaction.txn_type != "failed", Transaction.transfer_group_id.is_(None))
            .order_by(Transaction.date, Transaction.id)
        )
    )
    outs: dict[tuple[int, int], list[Transaction]] = defaultdict(list)
    for t in rows:
        if t.direction == "out":
            outs[(t.account_id, t.amount_paise)].append(t)
    used: set[int] = set()
    pairs: list[Pair] = []
    for t in rows:
        text = t.raw_narration or t.description or ""
        if t.direction != "in" or not CAME_BACK.search(text) or "REFUND" in text.upper():
            continue
        back_refs = refs(text)
        best: tuple[int, int, Transaction] | None = None
        for o in outs.get((t.account_id, t.amount_paise), []):
            if o.id in used or not (0 <= (t.date - o.date).days <= MAX_DAYS):
                continue
            score = (0 if back_refs & refs(o.raw_narration or "") else 1, (t.date - o.date).days)
            if best is None or score < best[:2]:
                best = (*score, o)
        if best is None:
            continue
        o = best[2]
        used.add(o.id)
        pairs.append(
            Pair(
                o.id,
                t.id,
                names.get(t.account_id, ""),
                t.amount_paise,
                o.date,
                t.date,
                o.raw_narration or o.description or "",
                text,
                sure=best[0] == 0,
                owner_tagged=o.tag_source in OWNER_TAGS or t.tag_source in OWNER_TAGS,
            )
        )
    return pairs


def mark(s: Session, out_id: int, in_id: int) -> bool:
    o, i = s.get(Transaction, out_id), s.get(Transaction, in_id)
    if o is None or i is None or o.account_id != i.account_id or o.amount_paise != i.amount_paise:
        return False
    for t, other in ((o, i), (i, o)):
        t.txn_type, t.category_id, t.review_status, t.tag_source = "failed", None, "reviewed", TAG
        t.note = (
            f"Failed payment: came back on {other.date:%d %b %Y}"
            if t is o
            else f"Failed payment returned: left on {other.date:%d %b %Y}"
        )
    s.flush()
    return True


def declined() -> set[str]:
    try:
        return set(json.loads(settings_store.get(DECLINED_KEY, "[]") or "[]"))
    except (ValueError, TypeError):
        return set()


def decline(key: str) -> None:
    keys = declined() | {key}
    settings_store.set(DECLINED_KEY, json.dumps(sorted(keys)[-2000:]))


def auto_mark(s: Session) -> int:
    """Mark the sure pairs nobody tagged by hand. Returns how many pairs."""
    no = declined()
    n = 0
    for p in find(s):
        if p.sure and not p.owner_tagged and p.key not in no and mark(s, p.out_id, p.in_id):
            n += 1
    return n


def questions(s: Session) -> list[Pair]:
    """Pairs still to ask about, minus those answered No. New statements' sure pairs are marked on import,
    so what is left here is less sure, touches the owner's tags, or came from before this check existed."""
    no = declined()
    return [p for p in find(s) if p.key not in no]
