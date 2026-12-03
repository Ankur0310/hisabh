"""Insights dashboard (D75): your money story from your own data — net worth over time, money in vs out,
where it goes, what you've built, and a few highlights. Everything computed locally from transactions."""

from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from pfos.db.models import Category, Transaction
from pfos.db.session import per_generation
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import imports as import_svc
from pfos.services.reports import month_bounds, prev_month

BANKISH = ("bank", "cash", "credit_card")


def _months(first: date, last: date) -> list:
    out, y, m = [], last.year, last.month
    while (y, m) >= (first.year, first.month):
        out.append((y, m))
        y, m = prev_month(y, m)
    return out[::-1]


@per_generation  # kept until the data changes (only plain values inside, no database objects)
def build(s) -> dict:
    accts = acct_svc.list_accounts(s)
    kinds = {a.id: a.kind for a in accts}
    txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
    if not txns:
        return {"empty": True}
    cats = {c.id: c for c in s.scalars(select(Category))}
    cov = import_svc.coverage(s)
    bank_to = [c["to"] for a, c in cov.items() if kinds.get(a) == "bank" and c.get("to")]
    data_to = min(bank_to) if bank_to else max(t.date for t in txns)
    first = min(t.date for t in txns if kinds.get(t.account_id) == "bank") if bank_to else min(t.date for t in txns)
    months = _months(first, data_to)

    # --- per month: income / spending / invested from your banks
    rows = []
    for y, m in months:
        start, end = month_bounds(y, m)
        r = calc.income_and_expenses(txns, start, end)
        inv = sum(
            (t.amount_paise if t.txn_type == "investment" else -t.amount_paise)
            for t in txns
            if start <= t.date <= end
            and kinds.get(t.account_id) in BANKISH
            and t.txn_type in ("investment", "investment_withdrawal")
        )
        nw = calc.net_worth(accts, txns, end if end <= data_to else date.today())  # last month = now
        p = nw.parts
        rows.append(
            dict(
                label=start.strftime("%b %y"),
                y=y,
                m=m,
                income=r["income"],
                spending=r["expenses"],
                invested=inv,
                saved=r["income"] - r["expenses"],
                networth=nw.value,
                cash=p.get("bank", 0) + p.get("cash", 0) + p.get("fd", 0) - p.get("credit_card_outstanding", 0),
                investments=p.get("investment", 0) + p.get("crypto", 0),
                partial=end > data_to,
            )
        )
    last12 = rows[-12:]
    inc12, sp12 = sum(r["income"] for r in last12), sum(r["spending"] for r in last12)
    inv12 = sum(r["invested"] for r in last12)
    nw_now = rows[-1]["networth"]
    nw_then = rows[-13]["networth"] if len(rows) >= 13 else rows[0]["networth"]

    # --- where money goes (top-level expense categories, last 12 months)
    s12, e12 = date(last12[0]["y"], last12[0]["m"], 1), data_to
    r12 = calc.income_and_expenses(txns, s12, e12)
    by_top = defaultdict(int)
    for cid, amt in r12["by_category"].items():
        c = cats.get(cid)
        if c and c.kind == "expense":
            by_top[(c.parent or c).name] += amt
    where = sorted(((k, v) for k, v in by_top.items() if v > 0), key=lambda kv: -kv[1])
    top_where = where[:8]
    other = sum(v for _, v in where[8:])
    if other:
        top_where.append(("Everything else", other))

    # --- what you've built (investments by platform, invested amount)
    bal = acct_svc.balances(s, accts)
    built = sorted(
        (
            (a.name.replace("INDmoney ", ""), bal[a.id])
            for a in accts
            if a.kind in ("investment", "crypto") and bal[a.id] > 0
        ),
        key=lambda kv: -kv[1],
    )

    # --- highlights
    spend12 = [
        t
        for t in txns
        if s12 <= t.date <= e12 and t.txn_type in ("expense", "fee") and kinds.get(t.account_id) in BANKISH
    ]
    payee_amt, payee_n = Counter(), Counter()
    for t in spend12:
        name = (t.counterparty_name or "").strip() or (t.raw_narration or "")[:20]
        payee_amt[name] += t.amount_paise
        payee_n[name] += 1
    small = [t for t in spend12 if (t.note or "").startswith("Rule: Small spends")]
    fam_in = sum(
        t.amount_paise
        for t in txns
        if s12 <= t.date <= e12
        and t.category_id in {c.id for c in cats.values() if c.name == "Family"}
        and t.direction == "in"
    )
    fam_out = sum(
        t.amount_paise
        for t in txns
        if s12 <= t.date <= e12
        and t.category_id in {c.id for c in cats.values() if c.name == "Family"}
        and t.direction == "out"
    )
    full = [r for r in last12 if not r["partial"]]
    best = max(full, key=lambda r: r["saved"]) if full else None
    priciest = max(full, key=lambda r: r["spending"]) if full else None
    days = max(1, (e12 - s12).days + 1)
    streak = 0
    for r in reversed(full):
        if r["invested"] > 0:
            streak += 1
        else:
            break
    highlights = []
    if best and best["saved"] > 0:
        highlights.append(("Best saving month", f"{best['label']}", best["saved"], "saved"))
    if priciest:
        highlights.append(("Highest spending month", priciest["label"], priciest["spending"], "spent"))
    if payee_amt:
        k, v = payee_amt.most_common(1)[0]
        highlights.append(("Where most money went", k, v, f"{payee_n[k]} payments"))
    if payee_n:
        k, n = payee_n.most_common(1)[0]
        if not payee_amt or k != payee_amt.most_common(1)[0][0]:
            highlights.append(("Most frequent payee", k, payee_amt[k], f"{n} times"))
    if small:
        highlights.append(
            (
                "Small daily spends",
                f"₹{sum(t.amount_paise for t in small) / 100 / days:,.0f} a day",
                sum(t.amount_paise for t in small),
                f"{len(small)} payments",
            )
        )
    if streak:
        highlights.append(
            ("Investing streak", f"{streak} month{'s' if streak > 1 else ''} in a row", inv12, "invested in 12 months")
        )
    if fam_in or fam_out:
        highlights.append(
            (
                "Family",
                "money from home vs to family",
                fam_in - fam_out,
                f"₹{fam_in / 100:,.0f} in · ₹{fam_out / 100:,.0f} out",
            )
        )

    return dict(
        empty=False,
        rows=rows,
        data_to=data_to,
        nw_now=nw_now,
        nw_change=nw_now - nw_then,
        nw_from=rows[-13]["label"] if len(rows) >= 13 else rows[0]["label"],
        inc12=inc12,
        sp12=sp12,
        inv12=inv12,
        saved12=inc12 - sp12,
        rate12=round(100 * (inc12 - sp12) / inc12) if inc12 else None,
        avg_spend=sp12 // max(1, len([r for r in last12 if not r["partial"]]) or 1),
        where=top_where,
        where_total=sum(v for _, v in where),
        built=built,
        built_total=sum(v for _, v in built),
        highlights=highlights,
        period=f"{last12[0]['label']} – {data_to:%d %b %y}",
    )
