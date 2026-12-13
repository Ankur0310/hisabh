"""Financial plan (D90): the adviser's planning sheet as a calculation, from today to the end of life.

You (or your adviser's Excel) give: date of birth, when you want to retire, income and how fast it grows, monthly
expenses and their inflation, what you hold in each kind of investment with its expected return, the monthly
SIP into each and its yearly step-up, and your goals (cost today, year, inflation). The plan then works out,
year by year:
- before retirement: income, expenses, SIPs, each investment growing (SIP compounded monthly), goals paid
  from the corpus, what is left over going to cash;
- the FIRE number: the corpus needed on the day you retire so that expenses (growing with inflation, plus a
  margin) and later goals are paid until the end of life, with the corpus still earning;
- after retirement: the corpus paying expenses and goals — and the age it runs out, if it does;
- the age you could stop working (financial independence), the extra SIP to close a gap, the SIP each goal
  needs on its own, and the life cover your family would need (human life value).

All amounts here are rupees (floats); the app's own amounts are paise. Inputs are kept in settings ('fplan').
Nothing leaves the device.
"""

from __future__ import annotations

import json
import math
from copy import deepcopy
from datetime import date

from pfos import settings_store

KEY = "fplan"

# kinds of investment (the adviser sheet's growth charts), with a default expected yearly return
CLASSES = {
    "equity_mf": ("Equity mutual funds", 0.12),
    "direct_equity": ("Indian stocks", 0.13),
    "intl_equity": ("US stocks, ESOPs, RSUs", 0.12),
    "gold": ("Gold & silver", 0.08),
    "crypto": ("Crypto", 0.10),
    "debt": ("EPF, PPF, NPS, FDs, bonds", 0.075),
    "cash": ("Bank & cash", 0.03),
}
EQUITY = ("equity_mf", "direct_equity", "intl_equity")


def defaults() -> dict:
    return {
        "dob": "",
        "retire_age": 50,
        "life_age": 85,
        "income": {"monthly": 0.0, "growth": 0.05, "bonus_yearly": 0.0},
        "expenses": [],  # [{"name", "monthly", "inflation"}]
        "post": {"return": 0.08, "inflation": 0.06, "margin": 0.10},  # margin: miscellaneous on top of expenses
        "classes": {k: {"current": 0.0, "sip": 0.0, "step_up": 0.06, "return": r} for k, (_, r) in CLASSES.items()},
        "goals": [],  # [{"name", "year", "cost", "inflation", "every": 0 (once) or N years, "until": year}]
        "insurance": {"life_cover": 0.0, "health_cover": 0.0},
        "loans": 0.0,
        "emergency_months": 6,
        "accounts": {},  # {account id: class}: which of your accounts count as which kind (else a guess)
        "outside": {},  # {class: rupees}: held outside the app (EPF, ESOPs, physical gold…)
        "start": None,  # {"date", "values": {class: rupees}}: where the plan began, to measure lag against
        "source": "",
        # your life when you're free, in the freedom game: the same scene every month; only your age in it changes
        "dream": None,  # your dream life (fplan_dream): None until you choose; the game shows the hill-station one
    }


def load() -> dict:
    try:
        saved = json.loads(settings_store.get(KEY, "") or "{}")
    except ValueError:
        saved = {}
    return merge(defaults(), saved) if saved else {}


def merge(base: dict, new: dict) -> dict:
    out = deepcopy(base)
    for k, v in (new or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("accounts", "outside"):
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def save(p: dict) -> None:
    settings_store.set(KEY, json.dumps(p))


# ------------------------------------------------------------------ money maths
def fv_sip(monthly: float, rate: float, months: int = 12) -> float:
    """What `monthly` paid at the start of each month for `months` months grows to (Excel's FV, type 1)."""
    if monthly == 0:
        return 0.0
    i = rate / 12
    if i == 0:
        return monthly * months
    return monthly * ((1 + i) ** months - 1) / i * (1 + i)


def sip_for(target: float, rate: float, months: int) -> float:
    """Monthly SIP (start of month) that grows to `target` in `months` months."""
    if target <= 0:
        return 0.0
    if months <= 0:
        return target
    return target / fv_sip(1.0, rate, months)


def age_on(dob: str, on: date) -> float:
    if not dob:
        return 30.0
    b = date.fromisoformat(dob)
    return (on - b).days / 365.25


def _expenses_year(p: dict, i: float) -> float:
    return sum(float(e.get("monthly") or 0) * 12 * (1 + float(e.get("inflation", 0.06))) ** i for e in p["expenses"])


def goal_amounts(p: dict, start_year: int, last_year: int) -> dict:
    """{year: [(name, amount in that year's rupees)]}: one-time goals once, repeating goals every N years."""
    out: dict = {}
    for g in p["goals"]:
        y0, cost = int(g.get("year") or start_year), float(g.get("cost") or 0)
        if cost <= 0:
            continue
        every, until = int(g.get("every") or 0), int(g.get("until") or 0) or last_year
        years = [y0] if not every else list(range(y0, min(until, last_year) + 1, every))
        for y in years:
            if start_year <= y <= last_year:
                amt = cost * (1 + float(g.get("inflation", 0.06))) ** (y - start_year)
                out.setdefault(y, []).append((g.get("name") or "Goal", amt))
    return out


# ------------------------------------------------------------------ the projection
def project(p: dict, start: date, values: dict) -> dict:
    """Year by year from `start` (row 0 = `values`, what is held per class on that day) to the end of life."""
    age0 = age_on(p["dob"], start)
    retire, life = float(p["retire_age"]), float(p["life_age"])
    pre_years = max(0, math.ceil(retire - age0))
    total_years = max(pre_years, math.ceil(life - age0))
    classes = p["classes"]
    held = {k: float(values.get(k, 0)) for k in CLASSES}
    goals = goal_amounts(p, start.year, start.year + total_years)
    post = p["post"]
    rows = [_row(start.year, age0, "start", held, 0, 0, 0, [], 0)]
    short = None  # first year the plan spends more than comes in (cash below zero)
    for i in range(pre_years):
        year = start.year + i
        income = (float(p["income"]["monthly"]) * 12 + float(p["income"].get("bonus_yearly") or 0)) * (
            1 + float(p["income"]["growth"])
        ) ** i
        spend = _expenses_year(p, i)
        sips = {
            k: float(classes[k].get("sip") or 0) * (1 + float(classes[k].get("step_up") or 0)) ** i
            for k in CLASSES
            if k != "cash"
        }
        invest = sum(sips.values()) * 12
        due = goals.get(year, [])
        for k in CLASSES:
            r = float(classes[k].get("return") or 0)
            held[k] = held[k] * (1 + r) + fv_sip(sips.get(k, 0), r)
        held["cash"] += income - spend - invest  # what is left over stays in the bank
        _pay(held, sum(a for _, a in due))
        if short is None and held["cash"] < 0:
            short = year
        rows.append(_row(year + 1, age0 + i + 1, "work", held, income, spend, invest, due, 0))

    corpus = sum(held.values())
    at_retire = corpus
    spend0 = _expenses_year(p, pre_years) * (1 + float(post["margin"]))
    runs_out = None
    for j in range(total_years - pre_years):
        year = start.year + pre_years + j
        spend = spend0 * (1 + float(post["inflation"])) ** j
        due = goals.get(year, [])
        out = spend + sum(a for _, a in due)
        corpus = (corpus - out) * (1 + float(post["return"]))
        if corpus < 0 and runs_out is None:
            runs_out = round(age0 + pre_years + j)
        rows.append(_row(year + 1, age0 + pre_years + j + 1, "retired", {"total": corpus}, 0, spend, 0, due, corpus))

    need = fire_number(p, start, pre_years, total_years, goals)
    gap = max(0.0, need - at_retire)
    return {
        "age": round(age0, 1),
        "retire_in": pre_years,
        "retire_year": start.year + pre_years,
        "rows": rows,
        "at_retire": at_retire,
        "fire_number": need,
        "fire_simple": _expenses_year(p, 0) * 25,  # the 4% rule, in today's money, for comparison
        "gap": gap,
        "extra_sip": extra_sip(p, gap, pre_years),
        "runs_out_age": runs_out,
        "fi_age": fi_age(p, start, rows, goals, pre_years, total_years),
        "short_year": short,
        "goals": goal_table(p, start),
        "life_cover": life_cover(p, start, values),
    }


def _pay(held: dict, amount: float) -> None:
    """Pay a goal from everything held, in proportion (cash first only when it's all there is)."""
    if amount <= 0:
        return
    pos = {k: v for k, v in held.items() if v > 0}
    total = sum(pos.values())
    if total <= 0:
        held["cash"] -= amount
        return
    for k, v in pos.items():
        held[k] -= amount * v / total


def _row(year, age, phase, held, income, spend, invest, due, total) -> dict:
    by = {k: round(v) for k, v in held.items() if k != "total"}
    return {
        "year": year,
        "age": round(age, 1),
        "phase": phase,
        "income": round(income),
        "expenses": round(spend),
        "invest": round(invest),
        "goals": [{"name": n, "amount": round(a)} for n, a in due],
        "by_class": by,
        "total": round(sum(by.values()) if by else total),
    }


def _outflows_after(p: dict, start: date, retire_i: int, total_years: int, goals: dict) -> list[float]:
    post = p["post"]
    spend0 = _expenses_year(p, retire_i) * (1 + float(post["margin"]))
    return [
        spend0 * (1 + float(post["inflation"])) ** j + sum(a for _, a in goals.get(start.year + retire_i + j, []))
        for j in range(max(0, total_years - retire_i))
    ]


def fire_number(p: dict, start: date, retire_i: int, total_years: int, goals: dict) -> float:
    """The corpus needed on the day you retire: today's value (at the post-retirement return) of every
    expense and goal from then to the end of life."""
    r = float(p["post"]["return"])
    return sum(x / (1 + r) ** k for k, x in enumerate(_outflows_after(p, start, retire_i, total_years, goals)))


def fi_age(p: dict, start: date, rows: list, goals: dict, pre_years: int, total_years: int) -> float | None:
    """The first age at which what is held would already pay for the rest of life (if you stopped then)."""
    for i, row in enumerate(rows[: pre_years + 1]):
        if row["total"] >= fire_number(p, start, i, total_years, goals) > 0:
            return row["age"]
    return None


def extra_sip(p: dict, gap: float, years: int) -> float:
    """Extra monthly SIP (from now, stepped up like the plan's mutual funds) that closes the gap by retirement."""
    if gap <= 0 or years <= 0:
        return 0.0
    c = p["classes"]["equity_mf"]
    r, step = float(c.get("return") or 0.12), float(c.get("step_up") or 0)
    factor = sum(fv_sip((1 + step) ** i, r) * (1 + r) ** (years - 1 - i) for i in range(years))
    return gap / factor if factor else 0.0


def goal_table(p: dict, start: date) -> list:
    out = []
    for g in p["goals"]:
        y, cost = int(g.get("year") or start.year), float(g.get("cost") or 0)
        years = max(0, y - start.year)
        inflated = cost * (1 + float(g.get("inflation", 0.06))) ** years
        rate = p["classes"]["equity_mf"]["return"] if years >= 5 else 0.07  # near goals: safer money
        out.append(
            {
                "name": g.get("name") or "Goal",
                "year": y,
                "cost": round(cost),
                "inflation": g.get("inflation", 0.06),
                "every": int(g.get("every") or 0),
                "inflated": round(inflated),
                "years": years,
                "sip": round(sip_for(inflated, float(rate), years * 12 - start.month + 1 if years else 0)),
            }
        )
    return sorted(out, key=lambda x: x["year"])


def life_cover(p: dict, start: date, values: dict) -> dict:
    """Human life value: what your family would need if your income stopped today, less what you have."""
    roi, inf = float(p["post"]["return"]), float(p["post"]["inflation"])
    real = (1 + roi) / (1 + inf) - 1
    years = max(0, round(float(p["life_age"]) - age_on(p["dob"], start)))
    annual = _expenses_year(p, 0)
    pv_exp = annual * (1 - (1 + real) ** -years) / real if real else annual * years
    pv_goals = sum(
        a / (1 + roi) ** (y - start.year)
        for y, items in goal_amounts(p, start.year, start.year + years).items()
        for _, a in items
    )
    assets = sum(float(v) for v in values.values())
    need = pv_exp + pv_goals + float(p.get("loans") or 0) - assets
    have = float(p["insurance"].get("life_cover") or 0)
    return {"need": round(max(0, need)), "have": round(have), "gap": round(max(0, need - have))}
