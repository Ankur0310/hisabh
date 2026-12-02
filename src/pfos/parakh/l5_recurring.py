"""L5 — Recurring: series of payments to or from one payee, at a steady interval and a similar amount.

A series is asked about once (a series card in the Inbox), and the answer covers every past and future line in
it: it is saved as a series rule (a RecurringItem from the Inbox), bounded by amount, which L1 applies like any
other rule of yours. This layer never saves on its own.

How a series is found (design doc, section 9):
- lines grouped by payee and direction, people included; 3 or more lines;
- amounts within 10% of their median (a payee can have two series: rent and a smaller monthly amount);
- gaps weekly (7 ± 2 days), monthly (30 ± 5), quarterly (91 ± 10) or yearly (365 ± 15) for 80% of gaps;
  a skipped month or two still fits (a gap of about 60 or 90 days);
- monthly series: the day of the month within 5 days for 80% of lines (weekends and holidays move dates);
- habitual spending is left out: a shop paid more often outside the series than in it (daily chai, Swiggy).
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

PERIODS = {"weekly": (7, 2), "monthly": (30, 5), "quarterly": (91, 10), "yearly": (365, 15)}
FIT = 0.8
AMOUNT_TOL = 0.10
DAY_TOL = 5
MIN_LINES = 3
RULE_TOL_PCT = 20  # the saved series rule takes amounts within 20% of the usual amount

# Choices on a series card: (taxonomy key, label). The suggested ones come first.
OUT_PERSON = (
    ("housing.rent", "Rent"),
    ("people.family_support", "Family support"),
    ("housing.help", "Salary or wages I pay (maid, cook, driver)"),
    ("people.lent", "Money I lent"),
    ("people.borrowed_repaid", "Paying back money I borrowed"),
)
OUT_SHOP = (
    ("bills.other", "A bill"),
    ("bills.ott", "A subscription"),
    ("housing.rent", "Rent"),
    ("services.insurance", "Insurance"),
    ("invest.mutual_fund", "SIP or other investment"),
)
IN_ANY = (
    ("income.salary", "Salary"),
    ("people.lent_repaid", "Someone paying back money I lent"),
    ("income.rental", "Rent I receive"),
    ("income.gift", "Money from family"),
    ("people.borrowed", "Money I borrowed"),
)


@dataclass(frozen=True)
class Obs:
    """One statement line, as L5 sees it."""

    id: int
    key: str  # payee key
    name: str
    kind: str  # person / business / unknown
    direction: str
    day: date
    amount_paise: int
    account_id: int | None = None


@dataclass
class Series:
    key: str
    name: str
    kind: str
    direction: str
    frequency: str  # weekly / monthly / quarterly / yearly
    lines: list[Obs]
    usual_paise: int  # the median amount
    exact: bool  # every amount the same (EMIs, SIPs)
    day: int  # day of the month (monthly and longer) or weekday 0-6 (weekly)

    @property
    def ids(self) -> list[int]:
        return [o.id for o in self.lines]

    @property
    def count(self) -> int:
        return len(self.lines)

    @property
    def total_paise(self) -> int:
        return sum(o.amount_paise for o in self.lines)

    @property
    def first(self) -> date:
        return self.lines[0].day

    @property
    def last(self) -> date:
        return self.lines[-1].day

    @property
    def account_id(self) -> int | None:
        return Counter(o.account_id for o in self.lines).most_common(1)[0][0]

    @property
    def choices(self) -> tuple[tuple[str, str], ...]:
        base = IN_ANY if self.direction == "in" else OUT_PERSON if self.kind == "person" else OUT_SHOP
        first = self.suggests
        return tuple(sorted(base, key=lambda c: first.index(c[0]) if c[0] in first else len(first)))

    @property
    def suggests(self) -> tuple[str, ...]:
        """The likely answers, most likely first (the table in the design doc, section 9)."""
        if self.direction == "out" and self.kind == "person":
            if self.frequency == "monthly" and self.usual_paise >= 500000 and self.day <= 10:
                return ("housing.rent", "people.family_support")
            return ("people.family_support", "housing.help")
        if self.direction == "out":
            return ("invest.mutual_fund",) if self.exact else ("bills.other", "bills.ott")
        if self.kind == "person":
            return ("people.lent_repaid", "income.rental")
        if self.frequency == "monthly" and (self.day >= 25 or self.day <= 5):
            return ("income.salary",)
        return ("income.salary", "income.rental")

    def describe(self) -> str:
        """'₹18,000 to Ramesh around the 5th of each month, 14 times'"""
        rupees = f"₹{self.usual_paise // 100:,}" if self.exact else f"about ₹{self.usual_paise // 100:,}"
        who = f"{'to' if self.direction == 'out' else 'from'} {self.name}"
        days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        when = (
            f"every {days[self.day]}"
            if self.frequency == "weekly"
            else f"around the {_nth(self.day)} of each month"
            if self.frequency == "monthly"
            else "every three months"
            if self.frequency == "quarterly"
            else "once a year"
        )
        return f"{rupees} {who} {when}, {self.count} times"


def _nth(d: int) -> str:
    return f"{d}{'th' if 11 <= d % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')}"


def _clusters(obs: list[Obs]) -> list[list[Obs]]:
    """Lines split by amount where one amount jumps more than 10% above the one before."""
    out: list[list[Obs]] = []
    for o in sorted(obs, key=lambda o: o.amount_paise):
        if out and o.amount_paise <= out[-1][-1].amount_paise * (1 + AMOUNT_TOL):
            out[-1].append(o)
        else:
            out.append([o])
    return out


def _period(gaps: list[int]) -> str | None:
    for name, (p, tol) in PERIODS.items():
        steps = 1 if name == "weekly" else 3  # a skipped month or quarter still fits; a skipped week does not
        fits = [k for g in gaps for k in range(1, steps + 1) if abs(g - k * p) <= k * tol]
        ones = sum(1 for g in gaps if abs(g - p) <= tol)
        if len(fits) >= FIT * len(gaps) and ones >= len(gaps) / 2:
            return name
    return None


def _near_day(days: list[int]) -> int | None:
    """The usual day of the month, if 80% of days are within 5 of it (31st and 1st are 1 apart)."""
    usual = int(statistics.median(days))
    near = sum(1 for d in days if min(abs(d - usual), 31 - abs(d - usual)) <= DAY_TOL)
    return usual if near >= FIT * len(days) else None


def find_series(lines: list[Obs]) -> list[Series]:
    """Every series in these lines, biggest money first."""
    by: dict[tuple[str, str], list[Obs]] = defaultdict(list)
    for o in lines:
        if o.key:
            by[(o.key, o.direction)].append(o)
    out = []
    for (key, direction), group in by.items():
        if len(group) < MIN_LINES:
            continue
        for cl in _clusters(group):
            usual = int(statistics.median(o.amount_paise for o in cl))
            cl = sorted((o for o in cl if abs(o.amount_paise - usual) <= usual * AMOUNT_TOL), key=lambda o: o.day)
            if len(cl) < MIN_LINES:
                continue
            gaps = [(b.day - a.day).days for a, b in zip(cl, cl[1:])]
            freq = _period(gaps)
            if not freq:
                continue
            day = cl[-1].day.weekday() if freq == "weekly" else _near_day([o.day.day for o in cl])
            if day is None:
                continue
            last = cl[-1]
            others = [o for o in group if o not in cl and cl[0].day <= o.day <= last.day]
            if last.kind != "person" and len(others) > len(cl):  # habitual spending, not a commitment
                continue
            out.append(
                Series(
                    key=key,
                    name=last.name or key,
                    kind=last.kind,
                    direction=direction,
                    frequency=freq,
                    lines=cl,
                    usual_paise=usual,
                    exact=len({o.amount_paise for o in cl}) == 1,
                    day=day,
                )
            )
    out.sort(key=lambda s: -s.total_paise)
    return out


# ------------------------------------------------------------------ the Inbox: series cards and their answers
def _undecided(s) -> list:
    """Lines nobody has decided yet: the same lines the Train page asks about, still on a default tag or the
    AI's guess, and not in a series already."""
    from sqlalchemy import select

    from pfos.db.models import Category
    from pfos.tagging import train

    rows, _accts = train._eligible(s)
    upi = s.scalar(select(Category.id).where(Category.name == "UPI Payment", Category.parent_id.is_(None)))
    out = []
    for t in rows:
        note = t.note or ""
        if t.series_id or t.tag_source == "learned_rule":
            continue
        if (
            t.txn_type == "unclassified"
            or (upi is not None and t.category_id == upi)
            or t.tag_source in (None, "ai", "none")
            or "default" in note
            or "No rule" in note
        ):
            out.append(t)
    return out


def series_id_of(sr: Series) -> str:
    return f"{sr.key}|{sr.direction}|{sr.usual_paise}"


def cards(s) -> list[Series]:
    """Series among the undecided lines, biggest money first, minus the ones you skipped."""
    from pfos.tagging.learned import fill_counterparty

    obs = []
    for t in _undecided(s):
        fill_counterparty(t)
        obs.append(
            Obs(t.id, t.counterparty_key, t.counterparty_name or t.counterparty_key, t.counterparty_kind or "",
                t.direction, t.date, t.amount_paise, t.account_id)
        )  # fmt: skip
    skipped = _skipped()
    return [sr for sr in find_series(obs) if series_id_of(sr) not in skipped]


def _skipped() -> set[str]:
    import json

    from pfos import settings_store

    try:
        return set(json.loads(settings_store.get("series_skipped", "[]") or "[]"))
    except ValueError:
        return set()


def skip(sid: str) -> None:
    import json

    from pfos import settings_store

    settings_store.set("series_skipped", json.dumps(sorted(_skipped() | {sid})[-500:]))


def value_for(s, key: str) -> str:
    """A taxonomy key as the 'type|category id' value the transaction forms use."""
    from pfos.parakh.categories import ids_by_name
    from pfos.parakh.taxonomy import BY_KEY

    k = BY_KEY[key]
    cid = ids_by_name(s).get(k.category) if k.category else None
    return f"{k.txn_type}|{cid or ''}"


def save_answer(s, sr: Series, value: str, remember: bool = True, key: str = "") -> tuple[int, int]:
    """Your answer for a series: every line in it gets the answer, and (remember) a series rule is saved,
    bounded by amount, and applied to other lines of that payee that fit. Returns (lines answered, more lines
    the rule sorted)."""
    from pfos.db.models import RecurringItem, Transaction
    from pfos.parakh.record import record_answer
    from pfos.tagging.learned import PROTECTED, apply_series
    from pfos.web.routes.transactions import _apply_setas

    answered = []
    for tid in sr.ids:
        t = s.get(Transaction, tid)
        if t is None or t.review_status == "reviewed" or t.tag_source in PROTECTED:
            continue
        if not _apply_setas(s, t, value):
            if f"{t.txn_type}|{t.category_id or ''}" != value:
                continue  # not possible for this direction
            t.review_status, t.tag_source, t.tag_confidence = "reviewed", "owner", 1.0
        t.ai_suggestion = ""
        answered.append(t)
    if not answered:
        return 0, 0
    txn_type, cat = value.split("|", 1)
    item = None
    if remember:
        item = RecurringItem(
            name=sr.name[:100],
            counterparty_key=sr.key,
            direction=sr.direction,
            account_id=sr.account_id,
            txn_type=txn_type,
            category_id=int(cat) if cat.isdigit() else None,
            amount_paise=sr.usual_paise,
            tolerance_pct=RULE_TOL_PCT,
            frequency=sr.frequency,
            day=sr.day,
            is_active=True,
            source="inbox",
            key=key,
        )
        s.add(item)
        s.flush()
    for t in answered:
        if item is not None:
            t.series_id = item.id
        record_answer(s, t, "L8", "owner", f"Your answer for the series: {sr.describe()}", 1.0,
                      f"series:{item.id}" if item is not None else "", key=key)  # fmt: skip
    s.flush()
    more = apply_series(s, item, exclude_ids={t.id for t in answered}) if item is not None else 0
    return len(answered), more
