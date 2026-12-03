"""Investments view (BR-V1–V5) and US-stock rupees from bank payments (D28, D50)."""

import hashlib
import re
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Account, Holding, InvestmentOrder, Transaction
from pfos.db.session import per_generation


def us_handle() -> str:
    return settings_store.get("us_funding_handle", "finzoome")


def us_mirror_candidates(s):
    """Bank payments whose narration contains the US funding handle and aren't linked yet."""
    h = us_handle().lower()
    if not h:
        return []
    banks = {a.id for a in s.scalars(select(Account).where(Account.kind == "bank"))}
    return [
        t
        for t in s.scalars(
            select(Transaction).where(Transaction.transfer_group_id.is_(None), Transaction.direction == "out")
        )
        if t.account_id in banks and h in (t.raw_narration or "").lower()
    ]


def sync_us(s) -> int:
    """Mirror each matching bank payment into the US stocks account as rupees invested (linked pair)."""
    us = s.scalar(select(Account).where(Account.source_parser == "indmoney_us"))
    if not us:
        return 0
    n = 0
    for t in us_mirror_candidates(s):
        gid = str(uuid.uuid4())
        t.transfer_group_id, t.txn_type, t.category_id = gid, "investment", None
        if t.review_status == "needs_review":
            t.review_status = "auto_ok"
        s.add(
            Transaction(
                account_id=us.id,
                date=t.date,
                amount_paise=t.amount_paise,
                direction="in",
                txn_type="investment",
                raw_narration=f"Rupees sent for US stocks: {t.raw_narration}",
                description="",
                transfer_group_id=gid,
                tag_source="us_mirror",
                review_status="auto_ok",
                fingerprint=hashlib.sha256(f"usmirror|{t.id}".encode()).hexdigest(),
                import_id=t.import_id,
                note="Mirror of a bank payment to INDmoney US",
            )
        )
        n += 1
    return n


def fix_us_handle(s) -> int:
    """D67 one-time: 'indmoney.s' turned out to be the Indian ETF SIPs (gold, silver, Nasdaq/Nifty ETFs), whose
    buys are already in the Indian stocks report — mirroring them into US double counted ₹2.39 lakh. US money
    goes to INDmoney's US entity Finzoomers ('FINZOOME'). Removes those mirrors; the bank rows stay investments."""
    if settings_store.get("us_funding_handle", "indmoney.s") not in ("indmoney.s", ""):
        return 0
    n = 0
    for m in list(s.scalars(select(Transaction).where(Transaction.tag_source == "us_mirror"))):
        partner = s.scalar(
            select(Transaction).where(Transaction.transfer_group_id == m.transfer_group_id, Transaction.id != m.id)
        )
        if partner is not None and "indmoney.s" in (partner.raw_narration or "").lower():
            partner.transfer_group_id = None
            partner.txn_type = "investment"
            s.delete(m)
            n += 1
    s.flush()
    return n


def _norm(x: str) -> str:
    return re.sub(r"[^A-Z]", "", (x or "").upper())


def avg_cost(orders, isin: bool, ipo_lots=()):
    """Average-cost walk over orders. Returns (held {key: [qty, cost]}, gains [(date, minor)]).
    A sell of more shares than the reports bought takes its cost from a matching IPO payment (e.g. PhysicsWallah)."""
    held = defaultdict(lambda: [Decimal(0), Decimal(0)])
    gains, used = [], set()
    for o in sorted(orders, key=lambda o: (o.executed_at, o.id)):
        k = o.identifier[:11] if isin else o.identifier
        p = held[k]
        q, amt = Decimal(o.quantity or "0"), Decimal(o.amount_minor or 0)
        if o.side == "buy":
            p[0] += q
            p[1] += amt
            continue
        if p[0] < q:
            for i, lot in enumerate(ipo_lots):
                txt = lot.raw_narration or ""
                tok = _norm(txt.split("/")[3] if txt.count("/") > 3 else txt)[:5]
                if i not in used and lot.date <= o.executed_at and tok and tok in _norm(o.name):
                    p[0] = q
                    p[1] += lot.amount_paise
                    used.add(i)
                    break
        part = min(q, p[0]) if p[0] > 0 else Decimal(0)
        avg = p[1] / p[0] if p[0] > 0 else Decimal(0)
        gains.append((o.executed_at, int(amt - avg * part)))
        p[1] -= avg * part
        p[0] -= q
        if p[0] <= Decimal("0.000000001"):
            p[0], p[1] = Decimal(0), Decimal(0)
    return held, gains


def _category(s, name: str, kind: str):
    from pfos.db.models import Category

    c = s.scalar(select(Category).where(Category.name == name, Category.kind == kind))
    if not c:
        top = s.scalar(select(Category.sort_order).order_by(Category.sort_order.desc())) or 0
        c = Category(name=name, kind=kind, sort_order=top + 1)
        s.add(c)
        s.flush()
    return c


def _same_rows(old: list, wanted: list[dict], keys: tuple[str, ...]) -> bool:
    """True when the rows already there are exactly the ones wanted (compared on `keys`)."""
    have = sorted(tuple(getattr(t, k) for k in keys) for t in old)
    return have == sorted(tuple(w[k] for k in keys) for w in wanted)


def _replace(s, old: list, wanted: list[dict], keys: tuple[str, ...]) -> bool:
    """Rebuilt rows replace the old ones only when something differs: unchanged rows keep their ids, so the
    ledger (built from these rows) is not rebuilt on every start. Returns True if anything changed."""
    if _same_rows(old, wanted, keys):
        return False
    for t in old:
        s.delete(t)
    s.flush()
    for w in wanted:
        s.add(Transaction(**w))
    s.flush()
    return True


GAIN_KEYS = ("date", "amount_paise", "direction", "txn_type", "category_id", "raw_narration", "fingerprint")


def sync_booked_gains(s) -> int:
    """D68: when you sell, the profit (or loss) vs average cost is booked as income (or expense) on the
    investment account. The account then equals the cost of what you still hold — what INDmoney / CoinDCX
    call "invested" — and booked profit shows in your income. Worked out from the orders every time; the rows
    are only replaced when the result changed."""
    n = 0
    for a in s.scalars(select(Account).where(Account.source_parser.in_(("indmoney_equity", "coindcx")))):
        old = list(
            s.scalars(
                select(Transaction).where(Transaction.account_id == a.id, Transaction.tag_source == "booked_gain")
            )
        )
        orders = list(s.scalars(select(InvestmentOrder).where(InvestmentOrder.account_id == a.id)))
        wanted: list[dict] = []
        if orders:
            lots = list(
                s.scalars(
                    select(Transaction)
                    .where(
                        Transaction.account_id == a.id,
                        Transaction.tag_source == "ipo_mirror",
                        Transaction.direction == "in",
                    )
                    .order_by(Transaction.date)
                )
            )
            _, gains = avg_cost(orders, a.source_parser == "indmoney_equity", lots)
            by_month: dict = defaultdict(int)
            last_day: dict = {}
            for d, g in gains:
                key = (d.year, d.month)
                by_month[key] += g
                last_day[key] = max(last_day.get(key, d), d)
            profit = _category(s, "Investment profit (booked)", "income")
            loss = _category(s, "Investment loss (booked)", "expense")
            for key, g in sorted(by_month.items()):
                if not g:
                    continue
                d = last_day[key]
                wanted.append(
                    dict(
                        account_id=a.id,
                        date=d,
                        amount_paise=abs(g),
                        direction="in" if g > 0 else "out",
                        txn_type="income" if g > 0 else "expense",
                        category_id=profit.id if g > 0 else loss.id,
                        raw_narration=f"{'Profit' if g > 0 else 'Loss'} booked on sales in {d:%b %Y} (vs average cost)",
                        description="",
                        tag_source="booked_gain",
                        review_status="reviewed",
                        fingerprint=hashlib.sha256(f"gain|{a.id}|{key}".encode()).hexdigest(),
                        note="Automatic: sale price − average buying price",
                    )
                )
        _replace(s, old, wanted, GAIN_KEYS)
        n += len(wanted)
    s.flush()
    return n


def usd_rate() -> float:
    try:
        return float(settings_store.get("usd_inr_rate", "92") or 92)
    except ValueError:
        return 92.0


def sync_us_value(s) -> int:
    """D68: US stocks in rupees = cost of the US shares you hold (USD, from the orders) × your ₹/$ rate.
    One adjustment covers money sent from banks not in the app and exchange rates. It is replaced only when
    the amount changes (it keeps its date otherwise), so an unchanged book is not rebuilt every day."""
    us = s.scalar(select(Account).where(Account.source_parser == "indmoney_us"))
    if not us:
        return 0
    old = list(
        s.scalars(select(Transaction).where(Transaction.account_id == us.id, Transaction.tag_source == "us_value"))
    )
    orders = list(s.scalars(select(InvestmentOrder).where(InvestmentOrder.account_id == us.id)))
    if not orders:
        _replace(s, old, [], ("amount_paise",))
        return 0
    held, _ = avg_cost(orders, False)
    usd = sum(c for q, c in held.values() if q > 0) / 100  # dollars
    target = int(round(float(usd) * usd_rate() * 100))
    old_ids = {t.id for t in old}
    flows = sum(
        (t.amount_paise if t.direction == "in" else -t.amount_paise)
        for t in s.scalars(select(Transaction).where(Transaction.account_id == us.id))
        if t.id not in old_ids  # the adjustment itself is what we are working out
    )
    diff = target - us.opening_balance_paise - flows
    wanted = []
    if diff:
        from datetime import date as _d

        wanted.append(
            dict(
                account_id=us.id,
                date=_d.today(),
                amount_paise=abs(diff),
                direction="in" if diff > 0 else "out",
                txn_type="investment" if diff > 0 else "investment_withdrawal",
                raw_narration=f"US shares at cost ${float(usd):,.2f} × ₹{usd_rate():g}",
                description="",
                tag_source="us_value",
                review_status="reviewed",
                note="Automatic: matches INDmoney's invested $ (money sent from other banks, exchange rate)",
            )
        )
    _replace(s, old, wanted, ("amount_paise", "direction", "txn_type", "raw_narration"))  # not the date
    return 1


US_WITHDRAWAL = "INDMONEY GLOBAL"
BONDS = re.compile(r"ABANS(?! JEWEL)|WINT\s?WEALTH|WINTWEALTH|GRIP INVEST|GOLDEN\s?PI|JIRAAF", re.I)


def _mirror(s, bank_t, acct, direction, txn_type, text, tag, note):
    gid = str(uuid.uuid4())
    bank_t.transfer_group_id, bank_t.category_id, bank_t.ai_suggestion = gid, None, ""
    bank_t.txn_type = txn_type
    if bank_t.review_status == "needs_review":
        bank_t.review_status = "auto_ok"
    s.add(
        Transaction(
            account_id=acct.id,
            date=bank_t.date,
            amount_paise=bank_t.amount_paise,
            direction=direction,
            txn_type=txn_type,
            raw_narration=f"{text}: {bank_t.raw_narration}",
            description="",
            transfer_group_id=gid,
            tag_source=tag,
            review_status="auto_ok",
            fingerprint=hashlib.sha256(f"{tag}|{bank_t.id}".encode()).hexdigest(),
            import_id=bank_t.import_id,
            note=note,
        )
    )


def sync_platform_money(s) -> dict:
    """D64: money that moves between your bank and a platform but isn't in the platform's own report.
    - US stocks: money withdrawn back to the bank ('INDMONEY GLOBAL') reduces the US account.
    - Indian stocks: IPO applications paid from the bank (I/DR/…) add to the Indian stocks account —
      allotted shares (e.g. Jio Platforms, PhysicsWallah) are not in INDmoney's transactions report."""
    out = {"us_withdrawals": 0, "ipo": 0, "bonds": 0}
    banks = {a.id for a in s.scalars(select(Account).where(Account.kind == "bank"))}
    if not banks:
        return out
    us = s.scalar(select(Account).where(Account.source_parser == "indmoney_us"))
    ind = s.scalar(select(Account).where(Account.source_parser == "indmoney_equity"))
    free = list(
        s.scalars(
            select(Transaction).where(Transaction.transfer_group_id.is_(None), Transaction.account_id.in_(list(banks)))
        )
    )
    bonds = s.scalar(select(Account).where(Account.source_parser == "bonds_manual"))
    if not bonds and any(BONDS.search(t.raw_narration or "") and t.direction == "out" for t in free):
        first = min(t.date for t in free if BONDS.search(t.raw_narration or ""))
        bonds = Account(
            name="Bonds & MLDs",
            kind="investment",
            institution="Abans, Wint Wealth",
            source_parser="bonds_manual",
            asset_class="bonds",
            opening_date=first,
            sort_order=60,
        )
        s.add(bonds)
        s.flush()
    for t in free:
        text = (t.raw_narration or "").upper()
        if bonds and BONDS.search(text) and t.tag_source not in ("owner", "manual"):
            if t.direction == "out":
                _mirror(
                    s,
                    t,
                    bonds,
                    "in",
                    "investment",
                    "Invested",
                    "bond_mirror",
                    "Bond / market-linked debenture bought from your bank",
                )
            else:
                _mirror(
                    s,
                    t,
                    bonds,
                    "out",
                    "investment_withdrawal",
                    "Paid back",
                    "bond_mirror",
                    "Bond / MLD money back to your bank (interest or principal)",
                )
            out["bonds"] += 1
            continue
        if us and t.direction == "in" and US_WITHDRAWAL in text and t.tag_source not in ("owner", "manual"):
            _mirror(
                s,
                t,
                us,
                "out",
                "investment_withdrawal",
                "Rupees back from US stocks",
                "us_mirror",
                "Mirror of money withdrawn from INDmoney US to your bank",
            )
            out["us_withdrawals"] += 1
        elif ind and t.direction == "out" and text.startswith("I/DR/") and t.tag_source not in ("owner", "manual"):
            _mirror(
                s,
                t,
                ind,
                "in",
                "investment",
                "IPO application",
                "ipo_mirror",
                "IPO paid from your bank — shares allotted aren't in INDmoney's transactions report",
            )
            out["ipo"] += 1
        elif (
            ind
            and t.direction == "in"
            and text.startswith(("I/CR/", "I/RF/"))
            and t.tag_source not in ("owner", "manual")
        ):
            _mirror(
                s,
                t,
                ind,
                "out",
                "investment_withdrawal",
                "IPO refund",
                "ipo_mirror",
                "IPO money returned (not allotted)",
            )
            out["ipo"] += 1
    s.flush()
    return out


def summary(s, balances: dict) -> list:
    """Per investment account: invested amount + holdings."""
    out = []
    for a in s.scalars(
        select(Account)
        .where(Account.kind.in_(("investment", "crypto")), Account.is_archived.is_(False))
        .order_by(Account.sort_order)
    ):
        item = {"account": a, "invested": balances.get(a.id, 0), "holdings": [], "currency": "INR", "note": ""}
        hold = list(
            s.scalars(select(Holding).where(Holding.account_id == a.id).order_by(Holding.invested_paise.desc()))
        )
        orders = list(s.scalars(select(InvestmentOrder).where(InvestmentOrder.account_id == a.id)))
        if hold:
            grouped = defaultdict(lambda: {"name": "", "qty": Decimal(0), "invested": 0, "current": 0})
            for h in hold:
                g = grouped[h.identifier]
                g["name"] = g["name"] or h.name
                g["qty"] += Decimal(h.quantity or "0")
                g["invested"] += h.invested_paise
                g["current"] += h.current_paise or 0
            item["holdings"] = sorted(({"id": k, **v} for k, v in grouped.items()), key=lambda x: -x["invested"])
            item["as_of"] = hold[0].as_of
        elif orders:
            # D64: average cost of what you still hold = what INDmoney / CoinDCX call "invested"
            isin = a.source_parser == "indmoney_equity"
            grouped = defaultdict(lambda: {"name": "", "qty": Decimal(0), "cost": Decimal(0), "orders": 0})
            booked = Decimal(0)
            for o in sorted(orders, key=lambda o: (o.executed_at, o.id)):
                g = grouped[o.identifier[:11] if isin else o.identifier]
                if len(o.name or "") > len(g["name"]):
                    g["name"] = o.name
                q, amt = Decimal(o.quantity or "0"), Decimal(o.amount_minor or 0)
                if o.side == "buy":
                    g["qty"] += q
                    g["cost"] += amt
                else:
                    held = min(q, g["qty"]) if g["qty"] > 0 else Decimal(0)
                    avg = g["cost"] / g["qty"] if g["qty"] > 0 else Decimal(0)
                    booked += amt - avg * held
                    g["cost"] -= avg * held
                    g["qty"] -= q
                    if g["qty"] <= Decimal("0.000000001"):
                        g["qty"], g["cost"] = Decimal(0), Decimal(0)
                g["orders"] += 1
            item["holdings"] = sorted(
                (
                    {"id": k, "name": v["name"], "qty": v["qty"], "invested": int(v["cost"]), "orders": v["orders"]}
                    for k, v in grouped.items()
                    if v["qty"] > 0
                ),
                key=lambda x: -x["invested"],
            )
            item["currency"] = orders[0].currency
            item["cost_held"] = sum(h["invested"] for h in item["holdings"])
            item["booked"] = int(booked)
        if a.source_parser == "indmoney_us":
            item["note"] = (
                "Rupees = cost of the US shares you hold × your ₹/$ rate (below). "
                "Holdings are from the orders reports, at average cost in USD."
            )
        out.append(item)
    return out


# ---------------------------------------------------------------- D82: month-by-month investing per platform
NOT_FLOWS = ("booked_gain", "us_value", "reconcile")
SOLD_FOR = re.compile(r"sold for ₹([\d,]+\.\d+) \((gain|loss) ₹([\d,]+\.\d+)\)")


def _short(name: str) -> str:
    n = re.sub(r"^INDmoney\s+", "", name or "").strip()
    return n[:1].upper() + n[1:]


@per_generation  # kept until the data changes (only plain values inside, no database objects)
def monthly_flows(s, today=None) -> dict:
    """Per month and platform: money put in, money taken out (what you got back), net, and profit booked.
    From the platform accounts' own rows. Not flows: profit-booking rows, the US value line (cost of US shares paid
    from a bank that isn't in the app) and holdings-snapshot changes — those are values, not money moved."""
    from datetime import date as _date

    today = today or _date.today()
    accts = list(
        s.scalars(
            select(Account)
            .where(Account.kind.in_(("investment", "crypto")), Account.is_archived.is_(False))
            .order_by(Account.sort_order, Account.id)
        )
    )
    if not accts:
        return {"empty": True}
    ids = {a.id: a for a in accts}
    cell = defaultdict(lambda: {"in": 0, "out": 0, "gain": 0})
    skipped = defaultdict(int)
    for t in s.scalars(select(Transaction).where(Transaction.account_id.in_(list(ids)))):
        key = ((t.date.year, t.date.month), t.account_id)
        narr = t.raw_narration or ""
        if t.tag_source == "booked_gain":
            cell[key]["gain"] += t.amount_paise if t.direction == "in" else -t.amount_paise
            continue
        if t.tag_source in NOT_FLOWS or narr.startswith("Holdings snapshot"):
            skipped[t.account_id] += t.amount_paise if t.direction == "in" else -t.amount_paise
            continue
        if t.txn_type == "investment" and t.direction == "in":
            cell[key]["in"] += t.amount_paise
        elif t.txn_type == "investment_withdrawal" and t.direction == "out":
            m = SOLD_FOR.search(narr)  # mutual funds: the row is at cost; you got the sale value
            if m:
                g = int(round(float(m.group(3).replace(",", "")) * 100)) * (1 if m.group(2) == "gain" else -1)
                cell[key]["out"] += t.amount_paise + g
                cell[key]["gain"] += g
            else:
                cell[key]["out"] += t.amount_paise
    if not cell:
        return {"empty": True}
    used = [a for a in accts if any(k[1] == a.id for k in cell)]
    first = min(k[0] for k in cell)
    months, (y, m) = [], first
    while (y, m) <= (today.year, today.month):
        months.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    rows = []
    for ym in months:
        per = []
        for a in used:
            c = cell.get((ym, a.id), {"in": 0, "out": 0, "gain": 0})
            per.append({"in": c["in"], "out": c["out"], "net": c["in"] - c["out"], "gain": c["gain"]})
        tin, tout = sum(p["in"] for p in per), sum(p["out"] for p in per)
        rows.append(
            {
                "label": _date(*ym, 1).strftime("%b %y"),
                "y": ym[0],
                "m": ym[1],
                "per": per,
                "in": tin,
                "out": tout,
                "net": tin - tout,
                "gain": sum(p["gain"] for p in per),
                "partial": ym == (today.year, today.month),
            }
        )
    last12 = rows[-12:]
    full = [r for r in last12 if not r["partial"]] or last12
    plats = [
        {
            "id": a.id,
            "name": _short(a.name),
            "in": sum(r["per"][i]["in"] for r in rows),
            "out": sum(r["per"][i]["out"] for r in rows),
            "gain": sum(r["per"][i]["gain"] for r in rows),
        }
        for i, a in enumerate(used)
    ]
    for p in plats:
        p["net"] = p["in"] - p["out"]
    streak = 0
    for r in reversed([r for r in rows if not r["partial"]]):
        if r["net"] <= 0:
            break
        streak += 1
    return {
        "empty": False,
        "platforms": plats,
        "rows": rows,
        "now": rows[-1],
        "in12": sum(r["in"] for r in last12),
        "out12": sum(r["out"] for r in last12),
        "net12": sum(r["net"] for r in last12),
        "gain12": sum(r["gain"] for r in last12),
        "avg_net": sum(r["net"] for r in full) // len(full),
        "streak": streak,
        "not_flows": [{"name": _short(ids[a].name), "amount": v} for a, v in skipped.items() if v],
    }
