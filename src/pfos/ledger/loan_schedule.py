"""How each loan payment splits into interest and principal.

Interest builds up every day on what is owed: owed x yearly rate x days / 365 (the usual way Indian
lenders charge on a reducing balance). A payment pays the interest built up so far first; the rest
reduces what is owed. A payment smaller than that interest leaves the rest waiting for the next one.
A new rate applies from its date. When the lender's own figure for a date is typed in, it becomes the
amount owed from then on, and the gap (usually a small difference in how interest was counted) is
recorded as an adjustment.

Money is in paise. Rates are basis points a year (9.25% = 925). No database here: plain inputs and
outputs, so the arithmetic can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

YEAR_DAYS = 365
BP = 10_000


@dataclass(frozen=True)
class Event:
    day: date
    kind: str  # "rate" or "balance"
    value: int  # basis points, or the outstanding the lender showed (paise)


@dataclass(frozen=True)
class Payment:
    day: date
    key: int  # the caller's id for it (a ledger entry)
    amount: int  # paise paid towards the loan; below 0 = more borrowed (a disbursement)


@dataclass(frozen=True)
class Split:
    key: int
    day: date
    amount: int
    interest: int
    principal: int
    before_start: bool = False  # paid before the date the owed amount was given for: already counted in it


@dataclass(frozen=True)
class Adjustment:
    day: date
    amount: int  # + the lender's figure was higher than worked out, - lower
    lender_paise: int
    principal_before: int  # principal owed just before; lender_paise - this = interest built up + the gap


@dataclass
class Result:
    splits: list[Split] = field(default_factory=list)
    adjustments: list[Adjustment] = field(default_factory=list)
    owed: int = 0  # principal still owed after the last payment or event
    interest_due: int = 0  # interest built up since then, not yet paid
    rate_bp: int = 0
    day: date | None = None


def run(start: date, owed: int, rate_bp: int, events: list[Event], payments: list[Payment]) -> Result:
    """Walk the loan from `start`, when `owed` paise were owed, through rate changes, lender figures and
    payments in date order (on the same day: payments first, then the lender's figure, which includes them)."""
    timeline: list[tuple[date, int, Event | Payment]] = [(p.day, 0, p) for p in payments]
    timeline += [(e.day, 1, e) for e in events if e.day >= start]
    timeline.sort(key=lambda x: (x[0], x[1], getattr(x[2], "key", 0)))
    res = Result(owed=owed, rate_bp=rate_bp, day=start)
    accrued = Fraction(0)
    day = start
    for d, _, item in timeline:
        if isinstance(item, Payment) and d < start:
            res.splits.append(Split(item.key, d, item.amount, 0, 0, before_start=True))
            continue
        if d > day:
            accrued += Fraction(res.owed * res.rate_bp * (d - day).days, BP * YEAR_DAYS)
            day = d
        if isinstance(item, Payment):
            if item.amount <= 0:  # more borrowed: owed grows, no interest is paid
                res.owed -= item.amount
                res.splits.append(Split(item.key, d, item.amount, 0, item.amount))
                continue
            due = round(accrued)
            interest = min(item.amount, due)
            principal = item.amount - interest
            accrued -= interest
            res.owed -= principal
            res.splits.append(Split(item.key, d, item.amount, interest, principal))
        elif item.kind == "rate":
            res.rate_bp = item.value
        elif item.kind == "balance":
            worked_out = res.owed + round(accrued)
            res.adjustments.append(Adjustment(d, item.value - worked_out, item.value, res.owed))
            res.owed, accrued = item.value, Fraction(0)
    res.interest_due = round(accrued)
    res.day = day
    return res


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    days = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(y, m, min(d.day, days[m - 1]))


@dataclass(frozen=True)
class Projection:
    emis_left: int
    last_emi: date
    total_interest: int  # interest still to pay at this rate and EMI


def project(owed: int, rate_bp: int, emi: int, next_emi: date) -> Projection | None:
    """EMIs left at this rate and EMI, one a month from `next_emi`. None when the EMI never clears the loan
    (it does not cover the monthly interest) or no EMI is set."""
    if owed <= 0:
        return Projection(0, next_emi, 0)
    if emi <= 0:
        return None
    left, n, interest = Fraction(owed), 0, Fraction(0)
    while left > 0:
        month_interest = left * rate_bp / (BP * 12)
        if emi <= month_interest:
            return None
        interest += month_interest
        left = left + month_interest - emi
        n += 1
        if n > 600:
            return None
    return Projection(n, add_months(next_emi, n - 1), round(interest))


def financial_year(d: date) -> str:
    """Indian financial year label: 1 April 2026 to 31 March 2027 is "FY 2026-27"."""
    y = d.year if d.month >= 4 else d.year - 1
    return f"FY {y}-{str(y + 1)[2:]}"
