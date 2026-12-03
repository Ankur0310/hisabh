"""My plan (D76): your financial plan (e.g. from your adviser) set against what your statements actually show —
monthly spending buckets vs budget, monthly investing vs plan, goals, the long-term corpus path and the
adviser's action points. The plan itself is stored as JSON in settings ('financial_plan'); nothing leaves
the laptop."""

import json
import re
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from pfos import settings_store
from pfos.db.models import Category, Goal, Transaction
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import goals as goal_svc
from pfos.services.reports import prev_month

BANKISH = ("bank", "cash", "credit_card")


def load() -> dict:
    try:
        return json.loads(settings_store.get("financial_plan", "") or "{}")
    except ValueError:
        return {}


def save(p: dict):
    settings_store.set("financial_plan", json.dumps(p))


def _age(dob: date, on: date) -> float:
    return (on - dob).days / 365.25


def build(s, months_back: int = 4) -> dict:
    p = load()
    if not p:
        return {"empty": True}
    today = date.today()
    cats = {c.id: c for c in s.scalars(select(Category))}
    accts = acct_svc.list_accounts(s)
    kinds = {a.id: a.kind for a in accts}
    txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
    top_of = {cid: (c.parent_id or cid) for cid, c in cats.items()}
    bucket_of = {}
    for b in p.get("budgets", []):
        for cid in b.get("categories", []):
            bucket_of[cid] = b["name"]

    months, y, m = [], today.year, today.month
    for _ in range(months_back):
        months.append((y, m))
        y, m = prev_month(y, m)
    months.reverse()

    spend = {mm: defaultdict(int) for mm in months}
    unplanned = {mm: defaultdict(int) for mm in months}
    invest = {mm: defaultdict(int) for mm in months}
    groups = p.get("invest", [])
    rx = [(g["name"], re.compile("|".join(re.escape(x) for x in g.get("match", [])) or "$^", re.I)) for g in groups]
    for t in txns:
        key = (t.date.year, t.date.month)
        if key not in spend or kinds.get(t.account_id) not in BANKISH:
            continue
        if t.txn_type in ("expense", "fee", "refund"):
            sign = -1 if t.txn_type == "refund" else 1
            for cid, amt in calc.category_amounts(t):
                b = bucket_of.get(cid) or bucket_of.get(top_of.get(cid, cid))  # a sub-category can have its own bucket
                if b:
                    spend[key][b] += sign * amt
                else:
                    c = cats.get(top_of.get(cid, cid))
                    unplanned[key][c.name if c else "(no category)"] += sign * amt
        elif t.txn_type in ("investment", "investment_withdrawal"):
            sign = 1 if t.txn_type == "investment" else -1
            for name, r in rx:
                if r.search(t.raw_narration or ""):
                    invest[key][name] += sign * t.amount_paise
                    break
            else:
                invest[key]["Other"] += sign * t.amount_paise

    labels = [
        date(yy, mm, 1).strftime("%b %y") + (" (so far)" if (yy, mm) == (today.year, today.month) else "")
        for yy, mm in months
    ]
    # yearly buckets (big / one-time): last 12 months
    year_start = date(today.year - 1, today.month, 1)
    year_spend = defaultdict(int)
    for t in txns:
        if t.date >= year_start and kinds.get(t.account_id) in BANKISH and t.txn_type in ("expense", "fee", "refund"):
            for cid, amt in calc.category_amounts(t):
                b = bucket_of.get(cid) or bucket_of.get(top_of.get(cid, cid))
                if b:
                    year_spend[b] += -amt if t.txn_type == "refund" else amt
    budget_rows = []
    for b in p.get("budgets", []):
        vals = [spend[mm][b["name"]] for mm in months]
        budget_rows.append(
            dict(
                name=b["name"],
                monthly=b.get("monthly"),
                yearly=b.get("yearly"),
                actual=vals,
                year=year_spend[b["name"]],
                note=b.get("note", ""),
                cats=[cats[c].full_name for c in b.get("categories", []) if c in cats],
            )
        )
    invest_rows = []
    for g in groups + ([{"name": "Other", "monthly": 0}] if any(invest[mm]["Other"] for mm in months) else []):
        invest_rows.append(
            dict(
                name=g["name"],
                monthly=g.get("monthly", 0),
                actual=[invest[mm][g["name"]] for mm in months],
                note=g.get("note", ""),
            )
        )
    plan_inv = sum(g.get("monthly", 0) for g in groups)
    inv_tot = [sum(invest[mm].values()) for mm in months]
    other_spend = [sum(unplanned[mm].values()) for mm in months]

    bal = acct_svc.balances(s, accts)
    goals = [(g, goal_svc.progress(g, bal)) for g in s.scalars(select(Goal).order_by(Goal.target_date))]

    dob = date.fromisoformat(p["dob"]) if p.get("dob") else None
    nw = calc.net_worth(accts, txns).value
    path = p.get("corpus_path", [])  # [[age, rupees], ...]
    age_now = round(_age(dob, today), 1) if dob else None
    plan_now = None
    if path and age_now is not None:
        pts = sorted(path)
        for (a1, v1), (a2, v2) in zip(pts, pts[1:]):
            if a1 <= age_now <= a2:
                plan_now = int((v1 + (v2 - v1) * (age_now - a1) / (a2 - a1)) * 100)
        if plan_now is None and age_now <= pts[0][0]:
            plan_now = pts[0][1] * 100
    retire_age = p.get("retire_age")
    return dict(
        empty=False,
        p=p,
        labels=labels,
        budgets=budget_rows,
        invest=invest_rows,
        plan_inv=plan_inv,
        inv_tot=inv_tot,
        other_spend=other_spend,
        unplanned_now=sorted(unplanned[months[-2]].items(), key=lambda kv: -kv[1])[:6] if len(months) > 1 else [],
        goals=goals,
        nw=nw,
        age_now=age_now,
        plan_now=plan_now,
        path=path,
        retire_age=retire_age,
        years_left=round(retire_age - age_now, 1) if retire_age and age_now is not None else None,
        actions=p.get("actions", []),
        future=p.get("future_goals", []),
    )
