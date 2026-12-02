"""Money from a friend that matches no loan: usually their share of a bill I paid.

The old app labelled such money "loan repaid", but there was no loan: I paid a dinner, a friend sent
their share. Here each such payment is listed with the bills it could belong to (bills I paid in the
14 days before, bigger than the payment, preferably close to an equal split), and the owner says which.

Answering "share of bill B" corrects B the ledger way (reversal + corrected entry): my spend on B drops
by the share and the friend's "owes me" goes up by the same amount, which their payment then clears.
Other answers: "a loan from before my statements" (history) or "a gift / other income".
Answers are keyed by statement-line fingerprints, so they are replayed after every rebuild.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import (
    EntryRow,
    LedgerAccountRow,
    ObligationRow,
    PersonRow,
    PostingRow,
    SettlementRow,
    ShareAnswerRow,
    SplitRow,
    SplitShareRow,
    StatementLineRow,
)
from pfos.ledger.accounts import receivable_code
from pfos.ledger.events import EventType
from pfos.ledger.journal import Entry, Posting, PostingStatus
from pfos.people import service as people
from pfos.store import ledger as store

WINDOW_DAYS = 14
STRONG_DAYS = 7  # a bill clearly fits: an even split, paid this close, not rent or an EMI
NOT_SHARED = (  # kinds of spending a friend does not pay a share of
    "rent",
    "housing",
    "emi",
    "loan",
    "insurance",
    "tax",
    "invest",
    "family",
    "education",
    "fees",
    "card",
)
LIKELY_SHARED = (
    "food",
    "dining",
    "restaurant",
    "drink",
    "travel",
    "cab",
    "entertainment",
    "grocer",
    "rent",
    "trip",
    "movie",
)
HISTORY = "Equity:History:LoansBeforeStatements"
GIFT = "Income:Gifts and other"


@dataclass(frozen=True)
class Unexplained:
    entry_id: int
    person_key: str
    person_name: str
    date: date
    amount_paise: int  # the part no loan explains
    text: str
    payment_fp: str


@dataclass(frozen=True)
class Bill:
    entry_id: int
    date: date
    text: str
    paid_from: str
    total_paise: int
    category: str
    ways: int  # n if the payment is about total / n, else 0
    score: float
    bill_fp: str
    name: str = ""  # who was paid, for the card
    mine_paise: int = 0  # my spend in it: the most a share (or a payback) can move
    mine: int = 0  # my own payment to this person: -1 before theirs, +1 after; 0 for a bill
    strong: bool = False  # a bill that clearly fits (shown); weaker ones only when asked for


def _codes(s: Session) -> dict[int, str]:
    return dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.code)).tuples().all())


def _types(s: Session) -> dict[int, str]:
    return dict(s.execute(select(LedgerAccountRow.id, LedgerAccountRow.type)).tuples().all())


def _fp(s: Session, entry: EntryRow) -> str:
    for p in entry.postings:
        if p.statement_line_id is not None:
            line = s.get(StatementLineRow, p.statement_line_id)
            if line is not None:
                return line.fingerprint
    return ""


def unexplained(s: Session) -> list[Unexplained]:
    """Payments into a friend's 'owes me' account that no recorded loan or share explains."""
    people.rebuild_obligations(s)
    live = store.live_entry_ids(s)
    out: list[Unexplained] = []
    for p in people.active_people(s):
        acct = store.get_account(s, receivable_code(p.key))
        if acct is None:
            continue
        q = (
            select(EntryRow.id, PostingRow.amount_paise)
            .join(PostingRow, PostingRow.entry_id == EntryRow.id)
            .where(PostingRow.account_id == acct.id, PostingRow.amount_paise < 0)
            .order_by(EntryRow.date)
        )
        for eid, amt in s.execute(q).tuples():
            if eid not in live:
                continue
            covered = s.scalar(  # it paid back what they owed me
                select(func.coalesce(func.sum(SettlementRow.amount_paise), 0))
                .join(ObligationRow, ObligationRow.id == SettlementRow.obligation_id)
                .where(SettlementRow.entry_id == eid, ObligationRow.person_id == p.id)
            )
            e = s.get(EntryRow, eid)
            assert e is not None
            returned = s.scalar(  # they paid first and I paid them back soon after: they lent it to me
                select(func.coalesce(func.sum(SettlementRow.amount_paise), 0))
                .join(ObligationRow, ObligationRow.id == SettlementRow.obligation_id)
                .join(EntryRow, EntryRow.id == SettlementRow.entry_id)
                .where(
                    ObligationRow.source_entry_id == eid,
                    ObligationRow.person_id == p.id,
                    ObligationRow.direction == "i_owe",
                    EntryRow.date <= e.date + timedelta(days=people.PAID_BACK_DAYS),
                )
            )
            left = -amt - int(covered or 0) - int(returned or 0)
            if left > 0:
                out.append(Unexplained(eid, p.key, p.name, e.date, left, e.description, _fp(s, e)))
    return sorted(out, key=lambda u: u.date, reverse=True)


@dataclass(frozen=True)
class _Paid:
    """A live entry that could be a shared bill: paid from one of my accounts, with spending in it."""

    entry_id: int
    date: date
    text: str
    paid_from: str
    total_paise: int
    category: str
    mine_paise: int


Context = list[_Paid]


def context(s: Session, since: date | None = None) -> Context:
    """Every bill a share could belong to (since a date), read once for a whole list of questions."""
    from sqlalchemy.orm import selectinload

    codes, types, live = _codes(s), _types(s), store.live_entry_ids(s)
    q = select(EntryRow).options(selectinload(EntryRow.postings))
    if since is not None:
        q = q.where(EntryRow.date >= since)
    out = []
    for e in s.scalars(q):
        if e.id not in live:
            continue
        outs = [p for p in e.postings if p.amount_paise < 0 and types[p.account_id] in ("asset", "liability")]
        spend = [p for p in e.postings if p.amount_paise > 0 and types[p.account_id] == "expense"]
        if len(outs) != 1 or not spend:
            continue
        mine = max(spend, key=lambda p: p.amount_paise)
        out.append(
            _Paid(e.id, e.date, e.description, codes[outs[0].account_id].rsplit(":", 1)[-1], -outs[0].amount_paise,
                  codes[mine.account_id].split(":", 1)[1], mine.amount_paise)
        )  # fmt: skip
    return out


def payees(s: Session, ctx: Context) -> dict[int, str]:
    """Which person each payment in ctx went to (person key), for payments to people only. Read once per list."""
    from pfos.tagging.counterparty import extract

    out: dict[int, str] = {}
    for b in ctx:
        cp = extract(b.text)
        if cp.kind == "business":
            continue
        p = people.resolve(s, cp.key, cp.vpa)
        if p is not None:
            out[b.entry_id] = p.key
    return out


def _name(text: str) -> str:
    from pfos.tagging.counterparty import extract

    return extract(text).name or text[:40]


def suggestions(
    s: Session, u: Unexplained, limit: int = 4, ctx: Context | None = None, to: dict[int, str] | None = None
) -> list[Bill]:
    """Answers worth offering for a friend's payment, best first.

    First my own payments to that same person in the PAID_BACK_DAYS around theirs (they paid me back, or I
    paid them back), closest amount first. Then bills I paid in the WINDOW_DAYS before that it could be a
    share of; only a clear fit (even split, within STRONG_DAYS, not rent, EMIs and such) is marked strong.
    ctx / to: context(s) and payees(s, ctx), when asking for many payments at once."""
    if ctx is None:
        ctx = context(s, u.date - timedelta(days=people.PAID_BACK_DAYS))
    if to is None:
        to = payees(s, ctx)
    own: list[Bill] = []
    for b in ctx:
        gap = (b.date - u.date).days
        if to.get(b.entry_id) != u.person_key or b.entry_id == u.entry_id or abs(gap) > people.PAID_BACK_DAYS:
            continue
        close = abs(b.mine_paise - u.amount_paise) <= 0.05 * u.amount_paise
        own.append(Bill(b.entry_id, b.date, b.text, b.paid_from, b.total_paise, b.category, 0,
                        (3.0 if close else 1.0) - abs(gap) / (people.PAID_BACK_DAYS + 1), "",
                        _name(b.text), b.mine_paise, 1 if gap > 0 else -1, close))  # fmt: skip
    start = u.date - timedelta(days=WINDOW_DAYS)
    bills: list[Bill] = []
    for b in ctx:
        if not (start <= b.date <= u.date) or b.entry_id == u.entry_id or b.entry_id in to:
            continue
        if b.total_paise <= u.amount_paise or b.mine_paise < u.amount_paise:
            continue
        ratio = b.total_paise / u.amount_paise
        n = round(ratio)
        even = 2 <= n <= 8 and abs(ratio - n) / n <= 0.03
        shared = not any(w in b.category.lower() for w in NOT_SHARED)
        score = (2.0 if even else 0.0) + (1.0 if any(w in b.category.lower() for w in LIKELY_SHARED) else 0.0)
        score += 1.0 - (u.date - b.date).days / (WINDOW_DAYS + 1)
        strong = even and shared and (u.date - b.date).days <= STRONG_DAYS
        bills.append(Bill(b.entry_id, b.date, b.text, b.paid_from, b.total_paise, b.category, n if even else 0,
                          score, "", _name(b.text), b.mine_paise, 0, strong))  # fmt: skip
    best = sorted(own, key=lambda x: -x.score)[:3] + sorted(bills, key=lambda x: (not x.strong, -x.score))[:limit]
    out = []
    for x in best:  # the statement fingerprint, only for the ones shown
        row = s.get(EntryRow, x.entry_id)
        out.append(replace(x, bill_fp=_fp(s, row) if row is not None else ""))
    return out


def best_guess(bills: list[Bill]) -> Bill | None:
    """The one answer sure enough to offer as the guess: my payment of the same amount, or a clear bill."""
    return next((b for b in bills if b.mine and b.strong), None) or next(
        (b for b in bills if not b.mine and b.strong), None
    )


def _repost(s: Session, entry_id: int, postings: list[Posting], why: str) -> EntryRow:
    row = s.get(EntryRow, entry_id)
    assert row is not None
    store.reverse(s, entry_id, date.today(), why)
    for p in row.postings:
        p.statement_line_id = None
    s.flush()
    return store.save_entry(s, Entry(row.date, row.description, tuple(postings), source="answer"))


def _postings(s: Session, entry_id: int) -> list[Posting]:
    return list(store.load_entry(s, entry_id).postings)


def apply_share(
    s: Session, payment_entry_id: int, bill_entry_id: int, person_key: str, share_paise: int, payback: bool = False
) -> int:
    """Move share_paise of a bill from my spend to the friend's 'owes me'. Returns the corrected bill entry id.
    payback: the "bill" is my own payment to that friend, which their payment settles (no split is recorded)."""
    person = s.scalar(select(PersonRow).where(PersonRow.key == person_key))
    assert person is not None
    rcv = people.person_account(s, person, owes_me=True)
    old = _postings(s, bill_entry_id)
    types = {code: t for code, t in s.execute(select(LedgerAccountRow.code, LedgerAccountRow.type)).tuples()}
    spend = max(
        (p for p in old if p.amount_paise > 0 and types.get(p.account) == "expense"), key=lambda p: p.amount_paise
    )
    if spend.amount_paise < share_paise:
        raise ValueError("The share is bigger than my spend on that bill")
    new: list[Posting] = []
    for p in old:
        if p is spend:
            if p.amount_paise - share_paise:
                new.append(Posting(p.account, p.amount_paise - share_paise, p.status, p.statement_line_id, memo=p.memo))
        else:
            new.append(p)
    if payback:
        new.append(Posting(rcv, share_paise, PostingStatus.CONFIRMED, memo=f"money between me and {person.name}"))
        return _repost(s, bill_entry_id, new, f"Settled with {person.name}'s payment").id
    new.append(Posting(rcv, share_paise, PostingStatus.CONFIRMED, memo=f"share of bill, paid back by {person.name}"))
    fixed = _repost(s, bill_entry_id, new, f"{person.name} paid their share")
    split = SplitRow(entry_id=fixed.id, method="exact")
    s.add(split)
    s.flush()
    codes = _codes(s)
    for prow in fixed.postings:
        code = codes[prow.account_id]
        if types.get(code) == "expense" and prow.amount_paise > 0:
            s.add(SplitShareRow(split_id=split.id, person_id=None, amount_paise=prow.amount_paise))
        elif code.startswith("Assets:Receivable:"):
            who = s.scalar(select(PersonRow).where(PersonRow.key == code.split(":", 2)[2]))
            s.add(SplitShareRow(split_id=split.id, person_id=who.id if who else None, amount_paise=prow.amount_paise))
    store.record_event(
        s,
        EventType.SPLIT_CREATED,
        f"entry:{fixed.id}",
        {"person": person.key, "share": str(share_paise), "payment": str(payment_entry_id)},
    )
    return fixed.id


def apply_other(s: Session, payment_entry_id: int, person_key: str, target: str) -> None:
    """The friend's payment was not a share: a loan from before my statements, or a gift / other income."""
    store.ensure_account(s, target)
    old = _postings(s, payment_entry_id)
    rcv = receivable_code(person_key)
    _repost(
        s,
        payment_entry_id,
        [
            Posting(
                target if p.account == rcv else p.account, p.amount_paise, p.status, p.statement_line_id, memo=p.memo
            )
            for p in old
        ],
        "not a share of a bill",
    )


def answer(s: Session, u: Unexplained, kind: str, bill: Bill | None = None) -> None:
    """Apply and remember the owner's answer for one unexplained payment."""
    if kind == "share":
        assert bill is not None
        amount = min(u.amount_paise, bill.mine_paise) if bill.mine_paise else u.amount_paise
        how = "payback" if bill.mine else "share"
        apply_share(s, u.entry_id, bill.entry_id, u.person_key, amount, payback=how == "payback")
        s.add(ShareAnswerRow(payment_fp=u.payment_fp, kind=how, bill_fp=bill.bill_fp, amount_paise=amount))
    else:
        apply_other(s, u.entry_id, u.person_key, HISTORY if kind == "before_history" else GIFT)
        s.add(ShareAnswerRow(payment_fp=u.payment_fp, kind=kind, bill_fp="", amount_paise=u.amount_paise))
    s.flush()
    people.rebuild_obligations(s)


def _live_entry_by_fp(s: Session, fp: str) -> int | None:
    if not fp:
        return None
    live = store.live_entry_ids(s)
    q = (
        select(PostingRow.entry_id)
        .join(StatementLineRow, StatementLineRow.id == PostingRow.statement_line_id)
        .where(StatementLineRow.fingerprint == fp)
    )
    return next((eid for (eid,) in s.execute(q).all() if eid in live), None)


def replay(s: Session) -> int:
    """Re-apply saved answers after a rebuild. Returns how many were applied."""
    n = 0
    for a in s.scalars(select(ShareAnswerRow).order_by(ShareAnswerRow.id)):
        pay = _live_entry_by_fp(s, a.payment_fp)
        if pay is None:
            continue
        rcv_codes = {
            c
            for (c,) in s.execute(
                select(LedgerAccountRow.code).where(LedgerAccountRow.code.like("Assets:Receivable:%"))
            )
        }
        who = next((p.account.split(":", 2)[2] for p in _postings(s, pay) if p.account in rcv_codes), None)
        if who is None:
            continue
        if a.kind in ("share", "payback"):
            bill = _live_entry_by_fp(s, a.bill_fp)
            if bill is None:
                continue
            apply_share(s, pay, bill, who, a.amount_paise, payback=a.kind == "payback")
        else:
            apply_other(s, pay, who, HISTORY if a.kind == "before_history" else GIFT)
        n += 1
    return n
