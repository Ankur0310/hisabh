"""Loans the owner is repaying (an education loan, a home loan, a car loan).

A loan is an Account of kind "loan": its opening balance is what was owed on its opening date, and its
terms (the last digits of the loan number, the yearly rate, the EMI) are in `loans`. Payments come from
any of the owner's accounts. A statement line is a payment to the loan when its text holds the loan
number's last digits, or when the owner answered "EMI for my loan" for that payee in the Inbox.

When the ledger is built, each payment is first posted whole against the loan; `split_payments` then
divides it into interest (an expense, "Loan interest") and principal (less owed), using
`ledger.loan_schedule`. Nothing here is stored that a rebuild could lose: the split is worked out
again from the terms, rate changes, lender figures and payments every time.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import EntryRow, LedgerAccountRow, LoanEventRow, LoanRow, PostingRow
from pfos.db.models import Account, Transaction
from pfos.importers import registry
from pfos.ledger.journal import Entry, Posting
from pfos.ledger.loan_schedule import Event, Payment, Projection, add_months, financial_year, project, run
from pfos.store import ledger as store

LOAN_PREFIX = "Liabilities:Loan:"
INTEREST_PREFIX = "Expenses:Loan interest:"
BEFORE_START = "Equity:History:LoanBeforeStart"
CHECK = "Lender's balance for "
MIN_DIGITS = 4
MONEY_KINDS = ("bank", "cash", "credit_card")


def _seg(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace(":", "-")).strip() or "Unnamed"


def code_of(a: Account) -> str:
    return LOAN_PREFIX + _seg(a.name)


def interest_code(a: Account) -> str:
    return INTEREST_PREFIX + _seg(a.name)


def parse_rate(text: str) -> int:
    """'9.25' or '9.25%' -> 925 basis points."""
    try:
        v = Decimal(text.replace("%", "").strip() or "0")
    except InvalidOperation as e:
        raise ValueError("Enter the rate as a number, like 9.25") from e
    if v < 0 or v > 60:
        raise ValueError("Enter the yearly rate in %, like 9.25")
    return int((v * 100).to_integral_value())


def digits_only(text: str) -> str:
    return re.sub(r"\D", "", text or "")


# ---------------------------------------------------------------- creating and changing
def create(
    s: Session,
    name: str,
    lender: str,
    digits: str,
    owed_paise: int,
    as_of: date,
    rate_bp: int,
    emi_paise: int,
) -> Account:
    a = Account(
        name=name.strip()[:100],
        kind="loan",
        institution=lender.strip()[:100],
        source_parser=registry.MANUAL,
        opening_balance_paise=owed_paise,
        opening_date=as_of,
    )
    s.add(a)
    s.flush()
    s.add(LoanRow(account_id=a.id, ref_digits=digits_only(digits)[-20:], rate_bp=rate_bp, emi_paise=emi_paise))
    s.flush()
    return a


def terms(s: Session, account_id: int) -> LoanRow:
    row = s.scalar(select(LoanRow).where(LoanRow.account_id == account_id))
    if row is None:
        row = LoanRow(account_id=account_id)
        s.add(row)
        s.flush()
    return row


def add_event(s: Session, account_id: int, on: date, kind: str, value: int) -> None:
    if kind not in ("rate", "balance"):
        raise ValueError(kind)
    s.add(LoanEventRow(account_id=account_id, on_date=on, kind=kind, value=value))
    s.flush()


def remove_event(s: Session, account_id: int, event_id: int) -> None:
    row = s.get(LoanEventRow, event_id)
    if row is not None and row.account_id == account_id:
        s.delete(row)
        s.flush()


# ---------------------------------------------------------------- finding payments
@dataclass(frozen=True)
class LoanRef:
    account_id: int
    name: str
    code: str
    digits: str


def index(s: Session) -> list[LoanRef]:
    """Loans whose number is long enough to recognise in a statement line."""
    q = select(Account, LoanRow).join(LoanRow, LoanRow.account_id == Account.id).where(Account.kind == "loan")
    return [
        LoanRef(a.id, a.name, code_of(a), lr.ref_digits)
        for a, lr in s.execute(q).tuples()
        if len(lr.ref_digits) >= MIN_DIGITS
    ]


def match(t: Transaction, kind: str, refs: list[LoanRef]) -> str | None:
    """The loan this statement line pays, by the loan number's last digits in its text."""
    if not refs or t.direction != "out" or kind not in MONEY_KINDS:
        return None
    runs = re.findall(r"\d+", t.raw_narration or "")
    for r in refs:
        if any(same_number(run, r.digits) for run in runs):
            return r.code
    return None


def same_number(run: str, digits: str) -> bool:
    """Do a number in a statement line and the loan number end the same way? Banks print the full number,
    or only its last few digits; at least 5 digits must agree (all of them, if fewer were given)."""
    n = min(len(run), len(digits))
    return n >= min(5, len(digits)) and run[-n:] == digits[-n:]


# ---------------------------------------------------------------- splitting, at every ledger build
def _schedule_inputs(s: Session, a: Account, acct: LedgerAccountRow, interest: LedgerAccountRow | None):
    """Payments to the loan (whole amounts) and its events, from the live ledger."""
    live = store.live_entry_ids(s)
    payments: list[Payment] = []
    posting_of: dict[int, PostingRow] = {}
    ids = [acct.id] + ([interest.id] if interest is not None else [])
    q = (
        select(EntryRow)
        .join(PostingRow, PostingRow.entry_id == EntryRow.id)
        .where(PostingRow.account_id.in_(ids))
        .distinct()
        .order_by(EntryRow.date, EntryRow.id)
    )
    for e in s.scalars(q):
        if e.id not in live or e.description.startswith(("Opening balance", CHECK)):
            continue
        mine = [o for o in e.postings if o.account_id in ids]
        payments.append(Payment(e.date, e.id, sum(o.amount_paise for o in mine)))
        loan_side = next((o for o in mine if o.account_id == acct.id), None)
        if loan_side is not None:
            posting_of[e.id] = loan_side
    events = [
        Event(ev.on_date, ev.kind, ev.value)
        for ev in s.scalars(select(LoanEventRow).where(LoanEventRow.account_id == a.id).order_by(LoanEventRow.id))
    ]
    return payments, posting_of, events


def split_payments(s: Session) -> int:
    """Divide every whole payment to a loan into interest and principal. Returns payments split."""
    n = 0
    for a in s.scalars(select(Account).where(Account.kind == "loan")):
        acct = store.get_account(s, code_of(a))
        if acct is None:
            continue
        lr = s.scalar(select(LoanRow).where(LoanRow.account_id == a.id))
        payments, posting_of, events = _schedule_inputs(s, a, acct, None)
        res = run(a.opening_date, a.opening_balance_paise, lr.rate_bp if lr else 0, events, payments)
        interest = store.ensure_account(s, interest_code(a), f"Interest on {a.name}")
        for sp in res.splits:
            p = posting_of[sp.key]
            if sp.before_start:
                p.account_id = store.ensure_account(s, BEFORE_START).id
                p.memo = f"{p.memo} | paid before the amount owed on {a.opening_date:%d %b %Y}"
            elif sp.interest and sp.principal:
                p.amount_paise = sp.principal
                s.add(
                    PostingRow(
                        entry_id=sp.key,
                        account_id=interest.id,
                        amount_paise=sp.interest,
                        status=p.status,
                        memo=f"{p.memo.split('|', 1)[0].strip()} | loan interest",
                    )
                )
            elif sp.interest:  # all of it was interest
                p.account_id = interest.id
                p.memo = f"{p.memo} | loan interest"
            else:
                continue
            n += 1
        for adj in res.adjustments:  # the lender's figure: interest built up since the last payment, plus any gap
            moved = adj.lender_paise - adj.principal_before
            if moved:
                store.save_entry(
                    s,
                    Entry(
                        adj.day,
                        CHECK + a.name,
                        (
                            Posting(code_of(a), -moved, memo="lender's figure"),
                            Posting(interest_code(a), moved, memo="lender's figure"),
                        ),
                        source="system",
                    ),
                )
        s.flush()
    return n


# ---------------------------------------------------------------- what the loan page shows
@dataclass
class Summary:
    account_id: int
    name: str
    lender: str
    digits: str
    rate_bp: int
    emi_paise: int
    start: date
    owed_at_start: int
    owed_now: int  # principal still owed, as the ledger shows it
    interest_due: int  # interest built up since the last payment, at the current rate
    principal_paid: int
    interest_paid: int
    adjusted: int  # total of the lender-figure corrections (+ owed more than worked out)
    payments: int
    last_payment: date | None
    next_emi: date
    projection: Projection | None
    interest_by_fy: list[tuple[str, int]] = field(default_factory=list)
    events: list[LoanEventRow] = field(default_factory=list)
    recent: list[tuple[date, int, int, int]] = field(default_factory=list)  # (day, paid, interest, principal)

    @property
    def rate_text(self) -> str:
        return f"{self.rate_bp / 100:.2f}".rstrip("0").rstrip(".")

    @property
    def matches_payments(self) -> bool:
        return len(self.digits) >= MIN_DIGITS


def summary(s: Session, account_id: int) -> Summary | None:
    a = s.get(Account, account_id)
    if a is None or a.kind != "loan":
        return None
    lr = terms(s, a.id)
    acct = store.get_account(s, code_of(a))
    interest = store.get_account(s, interest_code(a))
    payments, _, events = _schedule_inputs(s, a, acct, interest) if acct is not None else ([], {}, [])
    res = run(a.opening_date, a.opening_balance_paise, lr.rate_bp, events, payments)
    splits = [sp for sp in res.splits if not sp.before_start]
    by_fy: dict[str, int] = defaultdict(int)
    for sp in splits:
        if sp.interest:
            by_fy[financial_year(sp.day)] += sp.interest
    last = max((sp.day for sp in splits if sp.amount > 0), default=None)
    next_emi = add_months(last, 1) if last else add_months(a.opening_date, 1)
    raw = store.account_balances(s).get(code_of(a), -a.opening_balance_paise)
    owed_now = -raw
    return Summary(
        account_id=a.id,
        name=a.name,
        lender=a.institution,
        digits=lr.ref_digits,
        rate_bp=res.rate_bp,
        emi_paise=lr.emi_paise,
        start=a.opening_date,
        owed_at_start=a.opening_balance_paise,
        owed_now=owed_now,
        interest_due=res.interest_due,
        principal_paid=sum(sp.principal for sp in splits if sp.amount > 0),
        interest_paid=sum(sp.interest for sp in splits),
        adjusted=sum(x.amount for x in res.adjustments),
        payments=sum(1 for sp in splits if sp.amount > 0),
        last_payment=last,
        next_emi=next_emi,
        projection=project(owed_now, res.rate_bp, lr.emi_paise, next_emi),
        interest_by_fy=sorted(by_fy.items(), reverse=True),
        events=list(
            s.scalars(select(LoanEventRow).where(LoanEventRow.account_id == a.id).order_by(LoanEventRow.on_date.desc()))
        ),
        recent=[(sp.day, sp.amount, sp.interest, sp.principal) for sp in reversed(splits[-12:])],
    )
