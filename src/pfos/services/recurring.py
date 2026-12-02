"""Recurring items (BR-R1–R5): detected from history, saved by you, matched to real transactions.

Detection (D51): same payee + direction + account, at least 3 times, regular gaps (weekly 6–8 days or
monthly 26–35 days), amounts within 15% of the typical amount, and seen recently.
Expected items never change balances or reports; they're shown as "expected" only.
"""

import calendar
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy import select

from pfos.db.models import RecurringItem, Transaction
from pfos.db.session import per_generation
from pfos.tagging.learned import fill_counterparty

SKIP_TYPES = {"unclassified", "emi_adjustment"}


@per_generation
def detect(s, today: date = None) -> list:
    today = today or date.today()
    have = {(r.counterparty_key, r.direction, r.account_id) for r in s.scalars(select(RecurringItem))}
    rows = defaultdict(list)
    for t in s.scalars(select(Transaction).where(Transaction.txn_type.notin_(SKIP_TYPES))):
        fill_counterparty(t)
        if t.counterparty_key:
            rows[(t.counterparty_key, t.direction, t.account_id)].append(t)
    latest = max((t.date for ts in rows.values() for t in ts), default=today)
    out = []
    for key, ts in rows.items():
        if key in have or len(ts) < 3:
            continue
        ts.sort(key=lambda t: t.date)
        gaps = [(b.date - a.date).days for a, b in zip(ts, ts[1:]) if (b.date - a.date).days > 0]
        if len(gaps) < 2:
            continue
        g = statistics.median(gaps)
        freq = "weekly" if 6 <= g <= 8 else "monthly" if 26 <= g <= 35 else None
        if not freq:
            continue
        amounts = [t.amount_paise for t in ts]
        typical = int(statistics.median(amounts))
        near = [a for a in amounts if abs(a - typical) <= typical * 0.15]
        if len(near) < 3 or (latest - ts[-1].date).days > (14 if freq == "weekly" else 45):
            continue
        tt = Counter((t.txn_type, t.category_id) for t in ts).most_common(1)[0][0]
        day = ts[-1].date.weekday() if freq == "weekly" else int(statistics.median(t.date.day for t in ts))
        out.append(
            dict(
                name=ts[-1].counterparty_name or key[0],
                key=key[0],
                direction=key[1],
                account_id=key[2],
                account=ts[-1].account.name,
                txn_type=tt[0],
                category_id=tt[1],
                amount=typical,
                frequency=freq,
                day=day,
                count=len(ts),
                last=ts[-1].date,
            )
        )
    out.sort(key=lambda d: -d["amount"])
    return out


def occurrences(item: RecurringItem, start: date, end: date) -> list:
    out = []
    if item.frequency == "weekly":
        d = start + timedelta(days=(item.day - start.weekday()) % 7)
        while d <= end:
            out.append(d)
            d += timedelta(days=7)
    elif item.frequency == "monthly":
        y, m = start.year, start.month
        while date(y, m, 1) <= end:
            d = date(y, m, min(item.day, calendar.monthrange(y, m)[1]))
            if start <= d <= end:
                out.append(d)
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def status_for_month(s, month_start: date, today: date = None) -> list:
    """Each active item's occurrences in the month: seen (matched to a real transaction) or expected."""
    today = today or date.today()
    end = date(month_start.year, month_start.month, calendar.monthrange(month_start.year, month_start.month)[1])
    out = []
    for item in s.scalars(select(RecurringItem).where(RecurringItem.is_active.is_(True)).order_by(RecurringItem.day)):
        tol = item.amount_paise * item.tolerance_pct / 100
        window = 4 if item.frequency == "weekly" else 6
        cands = list(
            s.scalars(
                select(Transaction).where(
                    Transaction.counterparty_key == item.counterparty_key,
                    Transaction.direction == item.direction,
                    Transaction.date >= month_start - timedelta(days=window),
                    Transaction.date <= end + timedelta(days=window),
                )
            )
        )
        used = set()
        for d in occurrences(item, month_start, end):
            match = next(
                (
                    t
                    for t in cands
                    if t.id not in used
                    and abs((t.date - d).days) <= window
                    and abs(t.amount_paise - item.amount_paise) <= tol
                    and (item.account_id is None or t.account_id == item.account_id)
                ),
                None,
            )
            if match:
                used.add(match.id)
            out.append(
                dict(item=item, date=d, seen=match, state="seen" if match else ("due" if d >= today else "missing"))
            )
    return out


def upcoming(s, today: date = None, days: int = 30) -> list:
    """What is due in the next `days`, and what was due this month but has not shown up (rent, EMI, salary):
    for the Money page. Weekly and monthly items only."""
    today = today or date.today()
    this = date(today.year, today.month, 1)
    nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    from sqlalchemy import func

    seen_till = dict(
        s.execute(select(Transaction.account_id, func.max(Transaction.date)).group_by(Transaction.account_id)).all()
    )
    latest = max(seen_till.values(), default=None)
    rows = status_for_month(s, this, today) + status_for_month(s, nxt, today)
    for x in rows:  # not "missing" when no statement covers that date yet: just expected
        till = seen_till.get(x["item"].account_id, latest)
        if x["state"] == "missing" and (till is None or till < x["date"]):
            x["state"] = "due"
    out = [
        x
        for x in rows
        if (x["state"] == "missing" and x["date"] >= this)
        or (x["state"] == "due" and this <= x["date"] <= today + timedelta(days=days))
    ]
    out.sort(key=lambda x: (x["state"] != "missing", x["date"]))
    return out
