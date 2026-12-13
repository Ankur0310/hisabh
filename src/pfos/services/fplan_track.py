"""Your financial plan against your money (D90): where you are vs where the plan says you should be today,
year on year, investing vs the plan's SIPs, and a progress score from 300 to 900 (like a credit score).

The score is worked out again whenever the page opens and after every import, from five parts:
- Saving and investing: how much of your income you keep, and how much you invest vs the plan's SIPs;
- Goals and FIRE on track: net worth vs the plan's path today, and the corpus you're heading for vs the FIRE number;
- Safety: months of expenses in the bank, credit cards without interest or late fees, EMIs vs income, insurance;
- Budgets kept: months your spending stayed inside each budget;
- Investments: investing every month, and a mix of investments close to the plan's.
Each part says what would raise it. One score per month is kept, to show the trend.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Account, Category, Holding, Transaction
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import fplan
from pfos.services.reports import month_bounds, prev_month

SCORES = "fplan_scores"  # {"YYYY-MM": score}
BANKISH = ("bank", "cash", "credit_card")
CLASS_OF_ASSET = {
    "mutual_funds": "equity_mf",
    "in_stocks": "direct_equity",
    "us_stocks": "intl_equity",
    "crypto": "crypto",
    "bonds": "debt",
}


def class_of(a: Account, p: dict) -> str | None:
    """Which kind of investment an account counts as (your choice in the plan, else a guess)."""
    chosen = p.get("accounts", {}).get(str(a.id))
    if chosen:
        return None if chosen == "none" else chosen
    if a.kind in ("bank", "cash", "credit_card", "loan"):
        return "cash"
    if a.kind == "fd":
        return "debt"
    if a.kind == "crypto":
        return "crypto"
    if a.asset_class in CLASS_OF_ASSET:
        return CLASS_OF_ASSET[a.asset_class]
    n = (a.name or "").lower()
    for word, k in (("gold", "gold"), ("us ", "intl_equity"), ("stock", "direct_equity"), ("epf", "debt")):
        if word in n:
            return k
    return "equity_mf"


def _value(s, a: Account, bal: int) -> int:
    """Today's value: the holdings' market value when the statement gives it, else what the app's lines add to."""
    hold = list(s.scalars(select(Holding).where(Holding.account_id == a.id)))
    if hold and all(h.current_paise is not None for h in hold):
        return sum(h.current_paise or 0 for h in hold)
    return bal


def actual(s, p: dict) -> dict:
    """What you hold today per kind, in rupees (credit cards and loans taken off cash), and per account."""
    accts = acct_svc.list_accounts(s)
    bal = acct_svc.balances(s, accts)
    by: defaultdict[str, float] = defaultdict(float)
    rows = []
    for a in accts:
        k = class_of(a, p)
        v = _value(s, a, bal.get(a.id, 0)) / 100
        if a.kind in ("credit_card", "loan"):
            v = -v
        if k:
            by[k] += v
        rows.append({"id": a.id, "name": a.name, "kind": a.kind, "class": k, "value": round(v)})
    for k, v in (p.get("outside") or {}).items():
        by[k] += float(v or 0)
    return {"by_class": {k: round(by.get(k, 0)) for k in fplan.CLASSES}, "accounts": rows}


def plan_on(rows: list, start: date, on: date) -> float:
    """The plan's total on a day, between its yearly points."""
    t = (on - start).days / 365.25
    if t <= 0:
        return rows[0]["total"]
    i = int(t)
    if i + 1 >= len(rows):
        return rows[-1]["total"]
    a, b = rows[i]["total"], rows[i + 1]["total"]
    return a + (b - a) * (t - i)


def _months_back(today: date, n: int, include_current=False) -> list[tuple[int, int]]:
    y, m = today.year, today.month
    out = []
    if not include_current:
        y, m = prev_month(y, m)
    for _ in range(n):
        out.append((y, m))
        y, m = prev_month(y, m)
    return out[::-1]


def monthly(s, txns, accts, today: date, n: int = 6) -> list[dict]:
    """Last n complete months: income, expenses, invested from your banks."""
    kinds = {a.id: a.kind for a in accts}
    cats = {c.id: c for c in s.scalars(select(Category))}
    out = []
    for y, m in _months_back(today, n):
        start, end = month_bounds(y, m)
        ie = calc.income_and_expenses(txns, start, end)
        spend: defaultdict[str, float] = defaultdict(float)  # by top category, for "keep X to about ₹Y"
        for cid, paise in ie["by_category"].items():
            c = cats.get(cid)
            if c is not None and c.kind == "expense" and paise > 0:
                spend[(c.parent or c).name] += paise / 100
        inv = 0
        for t in txns:
            if start <= t.date <= end and kinds.get(t.account_id) in BANKISH:
                if t.txn_type == "investment":
                    inv += t.amount_paise
                elif t.txn_type == "investment_withdrawal":
                    inv -= t.amount_paise
        out.append(
            {
                "month": f"{y}-{m:02d}",
                "income": ie["income"] / 100,
                "expenses": ie["expenses"] / 100,
                "invested": inv / 100,
                "spend": {k: round(v) for k, v in spend.items()},
            }
        )
    return out


def year_on_year(s, txns, accts, today: date) -> list[dict]:
    """Each calendar year with data: income, expenses, saved, invested, net worth at year end and its growth."""
    if not txns:
        return []
    first = min(t.date for t in txns).year
    kinds = {a.id: a.kind for a in accts}
    out: list[dict] = []
    prev: float | None = None
    for y in range(first, today.year + 1):
        start, end = date(y, 1, 1), min(date(y, 12, 31), today)
        ie = calc.income_and_expenses(txns, start, end)
        nw = calc.net_worth(accts, txns, end).value / 100
        inv = sum(
            (t.amount_paise if t.txn_type == "investment" else -t.amount_paise)
            for t in txns
            if start <= t.date <= end
            and kinds.get(t.account_id) in BANKISH
            and t.txn_type in ("investment", "investment_withdrawal")
        )
        if not (ie["income"] or ie["expenses"] or inv):  # a year with only opening balances: a base, not a row
            prev = nw
            continue
        out.append(
            {
                "year": y,
                "to": end.isoformat(),
                "income": ie["income"] / 100,
                "expenses": ie["expenses"] / 100,
                "saved": ie["savings"] / 100,
                "rate": ie["savings_rate"],
                "invested": inv / 100,
                "net_worth": nw,
                "growth": (nw - prev) / abs(prev) if prev else None,
            }
        )
        prev = nw
    return out


def planned_sip_on(p: dict, start: date, on: date) -> float:
    years = max(0, int((on - start).days / 365.25))
    return sum(
        float(c.get("sip") or 0) * (1 + float(c.get("step_up") or 0)) ** years
        for k, c in p["classes"].items()
        if k != "cash"
    )


# ------------------------------------------------------------------ the score
def inr(x: float) -> str:
    """₹12,34,567: Indian grouping."""
    n = round(abs(x))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2) : i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if x < 0 else "") + "₹" + s


def _part(key, name, got, most, detail, tip):
    return {
        "key": key,
        "name": name,
        "points": round(max(0, min(most, got))),
        "max": most,
        "detail": detail,
        "tip": tip,
    }


def score(s, p: dict, proj: dict, now: dict, months: list[dict], accts, txns, today: date) -> dict:
    parts = []
    last3 = [m for m in months[-3:] if m["income"] or m["expenses"]]
    inc = sum(m["income"] for m in last3)
    spent = sum(m["expenses"] for m in last3)
    inv = sum(m["invested"] for m in last3) / max(1, len(last3))
    rate = (inc - spent) / inc if inc else 0
    planned = planned_sip_on(p, _start(p, today), today)
    inv_share = inv / planned if planned else (1 if inv > 0 else 0)
    parts.append(
        _part(
            "saving",
            "Saving and investing",
            100 * min(1, max(0, rate) / 0.4) + 100 * min(1, inv_share),
            200,
            f"You kept {rate:.0%} of your income and invested {inr(inv)} a month"
            + (f" of the plan's {inr(planned)}." if planned else "."),
            "Raise the SIP to the plan's amount, or trim the biggest spending category."
            if inv_share < 1
            else "Keep the SIPs going; save 40% or more of income for full marks.",
        )
    )

    nw = sum(now["by_class"].values())
    want = plan_on(proj["plan"]["rows"], _start(p, today), today)
    ratio = nw / want if want > 0 else 1
    heading = proj["now"]["at_retire"] / proj["now"]["fire_number"] if proj["now"]["fire_number"] else 1
    parts.append(
        _part(
            "goals",
            "Goals and FIRE on track",
            120 * min(1, max(0, ratio)) + 80 * min(1, max(0, heading)),
            200,
            f"You have {inr(nw)}; the plan wanted {inr(want)} by today ({ratio:.0%}). At this pace you reach "
            f"{heading:.0%} of your FIRE number by {p['retire_age']}.",
            f"An extra SIP of {inr(proj['now']['extra_sip'])} a month closes the gap."
            if proj["now"]["extra_sip"]
            else "On track: keep going.",
        )
    )

    monthly_spend = spent / max(1, len(last3)) or sum(float(e["monthly"]) for e in p["expenses"])
    cash = max(0.0, now["by_class"].get("cash", 0))
    em = cash / monthly_spend if monthly_spend else 0
    target = float(p.get("emergency_months") or 6)
    kinds = {a.id: a.kind for a in accts}
    card_fees = sum(
        t.amount_paise / 100
        for t in txns
        if t.date >= today - timedelta(days=90) and kinds.get(t.account_id) == "credit_card" and t.txn_type == "fee"
    )
    emi = _emis(s) / 100
    emi_share = emi / (inc / max(1, len(last3))) if inc else 0
    life = proj["now"]["life_cover"]
    life_ok = 1 if life["need"] <= 0 else min(1, life["have"] / life["need"])
    health_ok = min(1, float(p["insurance"].get("health_cover") or 0) / 1_000_000)
    safety = 60 * min(1, em / target) + (40 if card_fees == 0 else 10) + (25 if emi_share <= 0.3 else 10)
    safety += 15 * life_ok + 10 * health_ok
    tips = []
    if em < target:
        tips.append(f"build {target:.0f} months of expenses in the bank (you have {em:.1f})")
    if card_fees:
        tips.append(f"pay cards in full ({inr(card_fees)} interest or fees in 3 months)")
    if emi_share > 0.3:
        tips.append("bring EMIs under 30% of income")
    if life_ok < 1:
        tips.append(f"term cover of about {inr(life['need'])} (you have {inr(life['have'])})")
    if health_ok < 1:
        tips.append("health cover of ₹10 lakh or more")
    parts.append(
        _part(
            "safety",
            "Safety",
            safety,
            150,
            f"{em:.1f} months of expenses in the bank; EMIs {emi_share:.0%} of income; "
            f"card interest and fees {inr(card_fees)} in 3 months.",
            ("To raise it: " + "; ".join(tips) + ".") if tips else "Solid.",
        )
    )

    kept, total = _budgets_kept(s, today)
    parts.append(
        _part(
            "budgets",
            "Budgets kept",
            100 * (kept / total) if total else 50,
            100,
            f"{kept} of {total} budget-months inside the limit (last 3 months)." if total else "No budgets set yet.",
            "Set budgets for the categories you care about." if not total else "Look at the budgets you went over.",
        )
    )

    every = sum(1 for m in months if m["invested"] > 0)
    eq_now = sum(now["by_class"].get(k, 0) for k in fplan.EQUITY)
    invested_now = sum(v for k, v in now["by_class"].items() if k != "cash") or 1
    eq_plan = sum(float(p["classes"][k]["sip"]) for k in fplan.EQUITY)
    all_sip = sum(float(c["sip"]) for k, c in p["classes"].items() if k != "cash") or 1
    mix_off = abs(eq_now / invested_now - eq_plan / all_sip)
    parts.append(
        _part(
            "investments",
            "Investments",
            25 * every / max(1, len(months)) + 25 * max(0, 1 - mix_off / 0.3),
            50,
            f"Invested in {every} of the last {len(months)} months; {eq_now / invested_now:.0%} of investments in "
            f"equity (plan: {eq_plan / all_sip:.0%}).",
            "Invest every month, and move the mix toward the plan's."
            if every < len(months) or mix_off > 0.1
            else "Good.",
        )
    )
    got = sum(x["points"] for x in parts)
    most = sum(x["max"] for x in parts)
    total_score = round(300 + 600 * got / most)
    band = (
        "Excellent"
        if total_score >= 800
        else "Good"
        if total_score >= 700
        else "Fair"
        if total_score >= 600
        else "Needs work"
    )
    return {"score": total_score, "band": band, "parts": parts}


def _emis(s) -> int:
    try:
        from pfos.db.ledger_tables import LoanRow

        return sum(r.emi_paise or 0 for r in s.scalars(select(LoanRow)))
    except Exception:  # noqa: BLE001 — no loans table yet
        return 0


def _budgets_kept(s, today: date) -> tuple[int, int]:
    from pfos.services import budgets as budget_svc

    txns = list(s.scalars(select(Transaction)))
    kept = total = 0
    for y, m in _months_back(today, 3):
        start, end = month_bounds(y, m)
        for r in budget_svc.progress(s, txns, start, end)["rows"]:
            if r["budget"].amount_paise:
                total += 1
                kept += r["pct"] < 1
    return kept, total


def _start(p: dict, today: date) -> date:
    st = p.get("start") or {}
    return date.fromisoformat(st["date"]) if st.get("date") else today


# ------------------------------------------------------------------ everything for the page
def build(s, today: date | None = None) -> dict:
    today = today or date.today()
    p = fplan.load()
    if not p:
        try:
            suggested = suggest(s, today)
        except Exception:  # noqa: BLE001 — a suggestion is a convenience; the start page must open
            suggested = fplan.defaults()
        return {"empty": True, "suggested": suggested}
    accts = acct_svc.list_accounts(s)
    txns = list(s.scalars(select(Transaction)))
    now = actual(s, p)
    start = _start(p, today)
    start_values = (p.get("start") or {}).get("values") or now["by_class"]
    plan = fplan.project(p, start, start_values)  # the plan as made
    heading = fplan.project(p, today, now["by_class"])  # from what you have today, with the same SIPs
    months12 = monthly(s, txns, accts, today, 12)
    months = months12[-6:]
    proj = {"plan": plan, "now": heading}
    sc = score(s, p, proj, now, months, accts, txns, today)
    planned_now = plan_on(plan["rows"], start, today)
    return {
        "empty": False,
        "inputs": p,
        "classes": {k: name for k, (name, _) in fplan.CLASSES.items()},
        "start": start.isoformat(),
        "today": today.isoformat(),
        "actual": now,
        "net_worth": sum(now["by_class"].values()),
        "plan_today": planned_now,
        "plan": plan,
        "heading": heading,
        "months": months,
        "planned_sip": planned_sip_on(p, start, today),
        "years": year_on_year(s, txns, accts, today),
        "score": sc,
        "score_history": history(),
        "game": _game(p, today, now["by_class"], months12, heading),
    }


def _game(p: dict, today: date, by_class: dict, months: list[dict], heading: dict) -> dict | None:
    from pfos.services import fplan_game

    try:
        from pfos.services import fplan_story

        game = fplan_game.build(p, today, by_class, months, heading) | {"history": fplan_game.history()}
        game["story"] = fplan_story.build(game, today)
        return game
    except Exception:  # noqa: BLE001 — the game is extra; the plan page must open
        import logging

        logging.getLogger(__name__).exception("freedom game failed")
        return None


def remember(out: dict, today: date) -> None:
    """After the plan is worked out: keep this month's score and lives for their trends."""
    remember_score(out["score"]["score"], today)
    if out.get("game"):
        from pfos.services import fplan_game

        fplan_game.remember(out["game"]["free_at"], today)


def suggest(s, today: date) -> dict:
    """A first plan from what the app already knows: holdings per kind, average spending and income."""
    p = fplan.defaults()
    now = actual(s, p)
    for k, v in now["by_class"].items():
        p["classes"][k]["current"] = v
    months = monthly(s, list(s.scalars(select(Transaction))), acct_svc.list_accounts(s), today)
    seen = [m for m in months if m["income"] or m["expenses"]]
    if seen:
        p["income"]["monthly"] = round(sum(m["income"] for m in seen) / len(seen))
        p["expenses"] = [{"name": "Monthly spending", "monthly": round(sum(m["expenses"] for m in seen) / len(seen)),
                          "inflation": 0.06}]  # fmt: skip
        p["classes"]["equity_mf"]["sip"] = max(0, round(sum(m["invested"] for m in seen) / len(seen)))
    # the date of birth from the monthly plan, if one was set up (owner_facts are notes, not a record)
    try:
        old = json.loads(settings_store.get("financial_plan", "") or "{}")
        dob = str(old.get("dob") or "") if isinstance(old, dict) else ""
        date.fromisoformat(dob) if dob else None
    except ValueError:
        dob = ""
    p["dob"] = dob
    return p


def remember_score(value: int, today: date) -> None:
    """Keep this month's score for the trend. Call outside a session (settings open their own)."""
    hist = history()
    key = f"{today:%Y-%m}"
    if hist.get(key) != value:
        hist[key] = value
        settings_store.set(SCORES, json.dumps(dict(sorted(hist.items())[-36:])))


def history() -> dict:
    try:
        return json.loads(settings_store.get(SCORES, "") or "{}")
    except ValueError:
        return {}
