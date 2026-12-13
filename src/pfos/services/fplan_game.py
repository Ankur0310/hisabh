"""The freedom game (D91), hisabh Plus: your plan as free years, hearts and levels, from your real money.

- Free years: from the age you'd be free at (worked out every month, to the month, from what you hold and the plan
  from here on) to the end of the plan's life. Spending is paid in free life: every month says how many weeks or
  months of freedom it won or lost, and what ₹10,000 is worth in days of freedom.
- Hearts: 10 a year, one heart = one month of freedom. A month that pushes freedom later by 3 months takes 3
  hearts; a month that saves more than the plan gives them back. They come back full every January.
- Levels unlock from what you have: an emergency fund, no loans, the first lakhs invested, each step to FIRE.
- "Your life by your target age": the goals done by then, in your own words.
Nothing here is sent anywhere: it is arithmetic on the plan and your statements.
"""

from __future__ import annotations

import copy
import json
from datetime import date

from pfos import settings_store
from pfos.services import fplan, fplan_dream

LIVES = "fplan_lives"  # {"YYYY-MM": the age you'd be free at, as worked out that month}
HEARTS = 10  # a year; one heart = one month of freedom
PER = 10_000  # "₹10,000 is worth N days of freedom"
MILESTONES = (1e5, 1e6, 2.5e6, 5e6, 1e7, 2.5e7, 5e7, 1e8)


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
    life = float(p["life_age"])
    until = life - 1
    age = fplan.age_on(p["dob"], today)
    free = freedom_age(p, today, by_class, until)
    start = date.fromisoformat((p.get("start") or {}).get("date") or today.isoformat())
    spend = [m["expenses"] for m in months if m["expenses"]]
    report = months_report(p, start, today, by_class, months, free, until)
    lost = sum(m["months"] for m in report if m["months"] is not None and m["month"].startswith(f"{today.year}-"))
    days = None
    if free is not None:
        richer = freedom_age(p, today, by_class | {"equity_mf": float(by_class.get("equity_mf", 0)) + PER}, until)
        days = round((free - richer) * 365.25, 1) if richer is not None else None
    dream = fplan_dream.clean(p.get("dream"))
    dream_part = _dream(p, by_class, months, report, heading, free, target, dream)
    timeline = []  # the age you'd be free at after each month, walking back from today's
    after = free
    for m in reversed(report):
        if after is None:
            break
        if m["months"] is None:
            continue
        timeline.append({"month": m["month"], "free_at": round(after, 2), "change": m["months"]})
        after = after - m["months"] / 12
    return {
        "dream": dream,
        "chosen": bool(p.get("dream")),
        **dream_part,
        "timeline": timeline[:12][::-1],
        "target": target,
        "life": life,
        "free_at": free,
        "free_years": round(life - free, 2) if free is not None else 0.0,
        "ahead": round(target - free, 2) if free is not None else None,
        "age": round(age, 1),
        "hearts": {"total": HEARTS, "left": round(max(0.0, min(HEARTS, HEARTS - lost)), 1), "year": today.year},
        "per": PER,
        "days_per": days,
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


def remember(free_at: float | None, today: date) -> None:
    """Keep this month's freedom age for the trend. Call outside a session (settings open their own)."""
    if free_at is None:
        return
    hist = history()
    key = f"{today:%Y-%m}"
    if hist.get(key) != free_at:
        hist[key] = free_at
        settings_store.set(LIVES, json.dumps(dict(sorted(hist.items())[-36:])))


def history() -> dict:
    try:
        return json.loads(settings_store.get(LIVES, "") or "{}")
    except ValueError:
        return {}


def _dream(p: dict, by_class: dict, months: list[dict], report: list[dict], heading: dict, free, target: float,
           dream: dict) -> dict:  # fmt: skip
    """The dream-life story's numbers, all from code: FIRE progress, the level, this month's step back, the step."""
    years = int(heading.get("retire_in") or 0)
    fire_today = float(heading.get("fire_number") or 0) / (1 + float(p["post"]["inflation"])) ** years
    net = sum(float(v) for v in by_class.values())
    progress = net / fire_today if fire_today > 0 else 0.0
    rows = [(m, r) for m, r in zip(months, report) if r["saved"] is not None]
    month, rep = rows[-1] if rows else (None, None)
    change = rep["months"] if rep else None
    shortfall = (rep["planned"] - rep["saved"]) if rep else 0.0
    shown = progress - (max(0.0, shortfall) / fire_today if change and change > 0 and fire_today > 0 else 0.0)
    rate = round(rep["saved"] / month["income"] * 100) if rep and month and month["income"] else None
    earlier = [m for m, _ in rows[-4:-1]]
    step = fplan_dream.recovery(month, earlier, change, shortfall)
    g = {
        "dream": dream,
        "progress": round(progress, 4),
        "shown_progress": round(max(0.0, shown), 4),
        "level": fplan_dream.level_of(max(0.0, shown)),
        "savings_rate": rate,
        "month_change": change,
        "month_name": _month_name(month["month"]) if month else "",
        "step": step,
        "free_at": free,
        "target": target,
    }
    facts = fplan_dream.facts(g)
    return {
        "progress": g["progress"],
        "shown_progress": g["shown_progress"],
        "level": g["level"],
        "savings_rate": rate,
        "step": step,
        "facts": facts,
        "narration": fplan_dream.cached(facts) or fplan_dream.words(facts),
        "narrated_by": "ai" if fplan_dream.cached(facts) else "ours",
    }


def _month_name(ym: str) -> str:
    y, m = ym.split("-")
    return date(int(y), int(m), 1).strftime("%B %Y")
