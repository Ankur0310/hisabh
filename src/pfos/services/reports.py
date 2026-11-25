"""Reports (BR-D2–D6) and net worth history (BR-S5). Everything is computed from transactions, so it's
always consistent with balances; months after the data coverage date are flagged as incomplete."""

import calendar
from collections import defaultdict
from datetime import date

from sqlalchemy import select

from pfos.db.models import Category
from pfos.domain import calculations as calc


def month_bounds(y, m):
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def prev_month(y, m):
    return (y - 1, 12) if m == 1 else (y, m - 1)


def monthly(s, txns, y, m) -> dict:
    cats = {c.id: c for c in s.scalars(select(Category))}
    start, end = month_bounds(y, m)
    cur = calc.income_and_expenses(txns, start, end)
    py, pm = prev_month(y, m)
    prev = calc.income_and_expenses(txns, *month_bounds(py, pm))

    def top_level(by):
        out = defaultdict(int)
        for cid, amt in by.items():
            c = cats.get(cid)
            if c:
                out[(c.kind, (c.parent or c).id)] += amt
        return out

    a, b = top_level(cur["by_category"]), top_level(prev["by_category"])
    rows = []
    for kind, cid in set(a) | set(b):
        rows.append(
            dict(kind=kind, name=cats[cid].name, cid=cid, now=a.get((kind, cid), 0), before=b.get((kind, cid), 0))
        )
    rows.sort(key=lambda r: (r["kind"] != "income", -r["now"]))
    largest = sorted(
        (t for t in txns if start <= t.date <= end and t.txn_type in ("expense", "fee")), key=lambda t: -t.amount_paise
    )[:10]
    return dict(start=start, end=end, cur=cur, prev=prev, rows=rows, largest=largest)


def fy_months(fy_start_year: int):
    return [((fy_start_year if m >= 4 else fy_start_year + 1), m) for m in list(range(4, 13)) + [1, 2, 3]]


def yearly(txns, fy_start_year: int) -> list:
    out = []
    for y, m in fy_months(fy_start_year):
        r = calc.income_and_expenses(txns, *month_bounds(y, m))
        out.append(
            dict(
                y=y,
                m=m,
                label=date(y, m, 1).strftime("%b %y"),
                **{k: r[k] for k in ("income", "expenses", "savings")},
                rate=r["savings_rate"],
            )
        )
    return out


def category_series(s, txns, cid: int, months: int = 12, today: date = None) -> dict:
    today = today or date.today()
    cats = {c.id: c for c in s.scalars(select(Category))}
    ids = {cid} | {c.id for c in cats.values() if c.parent_id == cid}
    y, m = today.year, today.month
    series = []
    for _ in range(months):
        start, end = month_bounds(y, m)
        r = calc.income_and_expenses(txns, start, end)
        series.append(dict(label=start.strftime("%b %y"), amount=sum(r["by_category"].get(i, 0) for i in ids)))
        y, m = prev_month(y, m)
    series.reverse()
    rows = sorted(
        (
            t
            for t in txns
            if (t.category_id in ids or any(sp.category_id in ids for sp in t.splits))
            and t.txn_type in ("expense", "fee", "refund", "income")
        ),
        key=lambda t: t.date,
        reverse=True,
    )[:200]
    return dict(cat=cats[cid], series=series, rows=rows)


def networth_history(accounts, txns, months: int = 12, today: date = None, data_to: date = None) -> list:
    today = today or date.today()
    y, m = today.year, today.month
    out = []
    for _ in range(months):
        _, end = month_bounds(y, m)
        as_of = min(end, today)
        nw = calc.net_worth(accounts, txns, as_of)
        out.append(
            dict(
                label=end.strftime("%b %y"),
                as_of=as_of,
                value=nw.value,
                parts=nw.parts,
                complete=bool(data_to and as_of <= data_to),
            )
        )
        y, m = prev_month(y, m)
    out.reverse()
    return out
