"""The freedom game (D91): your plan as lives, levels and a monthly report, worked out from your real money.

- Lives are years. You choose the age you want to be free (the plan's retirement age) and the latest age you'd
  accept; the years between are your lives. Each month, from what you hold today and the plan's income, spending
  and SIPs from here on, hisabh works out the age you'd be free at. Every year past your target costs a life.
- Each month is blamed for exactly what it did: had that month gone as planned (saved what the plan saves), how much
  sooner would you be free? A month that saved more wins time back.
- Levels unlock from what you have: an emergency fund, no loans, the first lakhs invested, each step to FIRE.
- "Your life at your target age": the goals done by then, in your own words.
Nothing here is sent anywhere: it is arithmetic on the plan and your statements.
"""

from __future__ import annotations

import copy
import json
from datetime import date

from pfos import settings_store
from pfos.services import fplan

LIVES = "fplan_lives"  # {"YYYY-MM": lives left, in years}
MILESTONES = (1e5, 1e6, 2.5e6, 5e6, 1e7, 2.5e7, 5e7, 1e8)


def latest_age(p: dict) -> float:
    target = float(p["retire_age"])
    return max(target + 1, float(p.get("latest_age") or 0) or target + 10)


def freedom_age(p: dict, on: date, values: dict, until: float) -> float | None:
    """The age you'd be free at, to the month: the first moment what you hold (working, spending and investing as
    the plan says) would pay for the rest of life if you stopped. None if not even by `until`."""
    q = copy.deepcopy(p)
    q["retire_age"] = until
    age0 = fplan.age_on(q["dob"], on)
    pre = max(0, int(-(-(until - age0) // 1)))
    total = max(pre, int(-(-(float(q["life_age"]) - age0) // 1)))
    goals = fplan.goal_amounts(q, on.year, on.year + total)
    rows = fplan.project(q, on, values)["rows"]
    prev = None
    for i, row in enumerate(rows[: pre + 1]):
        gap = row["total"] - fplan.fire_number(q, on, i, total, goals)
        if gap >= 0:
            if prev is None:
                return round(row["age"], 2)
            a0, g0 = prev
            return round(a0 + (row["age"] - a0) * (-g0) / (gap - g0), 2)
        prev = (row["age"], gap)
    return None


def _planned_saving(p: dict, start: date, month: str) -> float:
    y, m = (int(x) for x in month.split("-"))
    i = max(0.0, (date(y, m, 15) - start).days / 365.25)
    inc = p["income"]
    income = (float(inc["monthly"]) * 12 + float(inc.get("bonus_yearly") or 0)) * (1 + float(inc["growth"])) ** int(i)
    return (income - fplan._expenses_year(p, int(i))) / 12


def months_report(p: dict, start: date, today: date, values: dict, months: list[dict], free: float | None,
                  until: float) -> list[dict]:  # fmt: skip
    """For each month: what you saved vs the plan, and how much sooner or later that made you free (in months)."""
    out = []
    r = float(p["classes"]["equity_mf"].get("return") or 0.12)
    for mo in months:
        if not (mo["income"] or mo["expenses"]):
            out.append({"month": mo["month"], "saved": None, "planned": None, "months": None})
            continue
        saved = mo["income"] - mo["expenses"]
        planned = _planned_saving(p, start, mo["month"])
        row = {"month": mo["month"], "saved": round(saved), "planned": round(planned), "months": None}
        if free is not None and float(p["income"]["monthly"] or 0) > 0:
            y, m = (int(x) for x in mo["month"].split("-"))
            grown = (planned - saved) * (1 + r) ** max(0.0, (today - date(y, m, 28)).days / 365.25)
            alt = dict(values)
            alt["equity_mf"] = float(alt.get("equity_mf", 0)) + grown
            other = freedom_age(p, today, alt, until)
            if other is not None:
                row["months"] = round((free - other) * 12, 1)  # > 0: this month cost you time
        out.append(row)
    return out


def levels(p: dict, by_class: dict, fire: float, free: float | None, age: float, monthly_spend: float) -> list:
    invested = sum(v for k, v in by_class.items() if k != "cash")
    net = sum(by_class.values())
    need_fund = float(p.get("emergency_months") or 6) * monthly_spend
    out = [
        {"name": "Emergency fund full", "got": need_fund > 0 and by_class.get("cash", 0) >= need_fund,
         "life": f"{int(p.get('emergency_months') or 6)} months of life covered if income stops."},
        {"name": "No loans", "got": float(p.get("loans") or 0) <= 0,
         "life": "Every rupee you earn works for you, not for a lender."},
    ]  # fmt: skip
    for x in MILESTONES:
        if x > max(invested * 4, 1e6):
            break
        out.append({"name": f"{_inr(x)} invested", "got": invested >= x,
                    "life": "Your money starts earning more than small raises do."})  # fmt: skip
    for share in (0.25, 0.5, 0.75):
        out.append({"name": f"{int(share * 100)}% of your FIRE number", "got": fire > 0 and net >= fire * share,
                    "life": "Work becomes more of a choice each step."})  # fmt: skip
    out.append({"name": "Financially free", "got": free is not None and free <= age,
                "life": "Work is optional. What you do with your days is yours."})  # fmt: skip
    return out


def _inr(x: float) -> str:
    return f"₹{x / 1e7:g} crore" if x >= 1e7 else f"₹{x / 1e5:g} lakh"


def life_at(p: dict, today: date, age: float, target: float) -> list[dict]:
    """The goals done by your target age, with the age you'll be: the life the plan buys."""
    out = []
    for g in sorted(p.get("goals") or [], key=lambda g: int(g.get("year") or today.year)):
        y = int(g.get("year") or today.year)
        at = age + (y - today.year)
        if y >= today.year and at <= target + 0.01:
            out.append({"name": g.get("name") or "Goal", "year": y, "age": round(at)})
    return out


def build(p: dict, today: date, by_class: dict, months: list[dict], heading: dict) -> dict:
    """Everything the game shows."""
    target = float(p["retire_age"])
    latest = latest_age(p)
    until = min(float(p["life_age"]) - 1, latest + 15)
    age = fplan.age_on(p["dob"], today)
    free = freedom_age(p, today, by_class, until)
    total = latest - target
    left = 0.0 if free is None else max(0.0, min(total, latest - free))
    start = date.fromisoformat((p.get("start") or {}).get("date") or today.isoformat())
    spend = [m["expenses"] for m in months if m["expenses"]]
    report = months_report(p, start, today, by_class, months, free, until)
    return {
        "target": target,
        "latest": latest,
        "lives": round(total, 1),
        "left": round(left, 2),
        "free_at": free,
        "ahead": round(max(0.0, target - free), 2) if free is not None else 0.0,
        "age": round(age, 1),
        "months": report,
        "levels": levels(
            p, by_class, float(heading.get("fire_number") or 0), free, age, sum(spend) / len(spend) if spend else 0
        ),  # fmt: skip
        "life_at": life_at(p, today, age, target),
        "needs": [
            x
            for x, ok in (
                ("your date of birth", bool(p.get("dob"))),
                ("your monthly income", float(p["income"]["monthly"] or 0) > 0),
            )
            if not ok
        ],  # fmt: skip
    }


def remember(left: float, today: date) -> None:
    """Keep this month's lives for the trend. Call outside a session (settings open their own)."""
    hist = history()
    key = f"{today:%Y-%m}"
    if hist.get(key) != left:
        hist[key] = left
        settings_store.set(LIVES, json.dumps(dict(sorted(hist.items())[-36:])))


def history() -> dict:
    try:
        return json.loads(settings_store.get(LIVES, "") or "{}")
    except ValueError:
        return {}
