"""Overview, settings and placeholder pages."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from pfos import config, security, settings_store
from pfos.db.models import Category, ImportBatch, SavedPassword, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
from pfos.domain.types import LIABILITY_KINDS
from pfos.ledger import fx
from pfos.people import service as people
from pfos.services import accounts as acct_svc
from pfos.services import backup as backup_svc
from pfos.services import fx as fx_rates
from pfos.services import imports as import_svc
from pfos.services import vault
from pfos.views import inbox as inbox_view
from pfos.views import ledger_view as lv
from pfos.web.templating import templates

router = APIRouter()


V0_GROUP = {"bank": "Bank accounts", "cash": "Cash", "fd": "Fixed deposits", "credit_card": "Cards", "loan": "Loans"}


def _v0_today(s, start, end):
    """Today from the original tables, for a database whose ledger is not built yet."""
    accts = acct_svc.list_accounts(s)
    txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
    bal = acct_svc.balances(s, accts)
    cov = import_svc.coverage(s)
    cats = {c.id: c for c in s.scalars(select(Category))}
    lines = []
    for a in accts:
        liab = a.kind in LIABILITY_KINDS
        cur = a.currency or "INR"
        rate = fx_rates.rate_micro(cur) or fx.MICRO
        lines.append(
            dict(
                name=a.name,
                group=V0_GROUP.get(a.kind, "Investments"),
                currency=cur,
                own=bal[a.id],
                balance=bal[a.id] if cur == "INR" else fx.to_inr(bal[a.id], rate),
                is_liability=liab,
                as_of=(cov.get(a.id) or {}).get("to"),
                href=f"/accounts/{a.id}",
            )
        )
    m = calc.income_and_expenses(txns, start, end)
    spend = defaultdict(int)
    for cid, amt in m["by_category"].items():
        c = cats.get(cid)
        if c and c.kind == "expense" and amt:
            top = cats.get(c.parent_id) if c.parent_id else c
            spend[(top or c).name] += amt
    invested = sum(
        t.amount_paise if t.direction == "out" else -t.amount_paise
        for t in txns
        if start <= t.date <= end
        and t.txn_type in ("investment", "investment_withdrawal")
        and t.account.kind in ("bank", "cash", "credit_card")
    )
    owed, owe = calc.lending_totals(txns)
    return dict(
        accounts=lines,
        total=sum(-x["balance"] if x["is_liability"] else x["balance"] for x in lines),
        income=m["income"],
        spend=lv.fold(sorted(((k, v) for k, v in spend.items() if v > 0), key=lambda kv: -kv[1])),
        invested=invested,
        owed=owed,
        owe=owe,
        people=[],
    )


def _from_first(months):
    """Drop the months before the first one with any money in or out (before the statements start)."""
    while months and not (months[0][1].income_paise or months[0][1].spent_paise or months[0][1].invested_paise):
        months = months[1:]
    return months


def _ledger_today(s, start, end):
    accts = lv.my_accounts(s)
    m = lv.month(s, start, end)
    owed, owe = lv.people_totals(s)
    vs = [v for v in people.views(s) if v.owes_me > 0 or v.i_owe > 0]
    vs.sort(key=lambda v: -max(v.owes_me, v.i_owe))
    return dict(
        accounts=[
            dict(
                name=a.name,
                group=a.group,
                balance=a.balance_paise,
                is_liability=a.is_liability,
                as_of=a.as_of,
                currency=a.currency,
                own=a.own_minor,
                href="/money?acct=" + quote(a.code),
            )
            for a in accts
        ],
        total=lv.total_paise(accts),
        income=m.income_paise,
        spend=lv.fold(m.spend),
        invested=m.invested_paise,
        repaid=m.repaid_paise,
        trend=[
            dict(
                label=day.strftime("%b %Y"),
                short=day.strftime("%b"),
                income=x.income_paise,
                spent=x.spent_paise,
                invested=x.invested_paise,
                repaid=x.repaid_paise,
            )
            for day, x in _from_first(lv.trend(s, start))
        ],
        owed=owed,
        owe=owe,
        people=[
            dict(name=v.person.name, key=v.person.key, owes_me=v.owes_me > 0, amount=max(v.owes_me, v.i_owe))
            for v in vs[:5]
        ],
    )


@router.get("/")
def today(request: Request, month: str = ""):
    from pfos.services import onboarding
    from pfos.web.routes.inbox import queue

    if onboarding.active():
        return RedirectResponse("/welcome", status_code=303)
    t0 = date.today()
    with session_scope() as s:
        months = sorted({(d.year, d.month) for (d,) in s.execute(select(Transaction.date))}, reverse=True) or [
            (t0.year, t0.month)
        ]
        try:
            y, m = (int(x) for x in month.split("-")) if month else months[0]
        except ValueError:
            y, m = months[0]
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        ledger = lv.has_ledger(s)
        d = _ledger_today(s, start, end) if ledger else _v0_today(s, start, end)
        d.setdefault("repaid", 0)
        d.setdefault("trend", [])
        items = queue(s) if ledger else []
        cov = import_svc.coverage(s)
        cov_dates = [c["to"] for c in cov.values()]
        uncl = (
            s.scalar(select(func.count()).select_from(Transaction).where(Transaction.txn_type == "unclassified")) or 0
        )
        spent = sum(v for _, v in d["spend"])
        kept = d["income"] - spent - d["invested"] - d.get("repaid", 0)
        return templates.TemplateResponse(
            request,
            "today.html",
            {
                "active": "/",
                "owner": settings_store.get("owner_name", ""),
                "d": d,
                "ledger": ledger,
                "spent": spent,
                "kept": kept,
                "pct": (lambda v: round(100 * v / d["income"]) if d["income"] > 0 else None),
                "needs": Counter(i.group for i in items),
                "need_first": inbox_view.first_of_groups(items),
                "n_items": len(items),
                "uncl_n": 0 if ledger else uncl,
                "months": [date(a, b, 1) for a, b in months],
                "sel": start,
                "month_label": start.strftime("%B %Y"),
                "data_to": min(cov_dates) if cov_dates else None,
                "n_people": len([p for p in d["people"] if p["owes_me"]]),
            },
        )


@router.get("/insights")
def insights_page(request: Request):
    from pfos.services import insights

    with session_scope() as s:
        d = insights.build(s)
        return templates.TemplateResponse(request, "insights.html", {"active": "/insights", "d": d})


@router.get("/settings")
def settings_page(request: Request, msg: str = "", error: str = ""):
    with session_scope() as s:
        pw = list(s.scalars(select(SavedPassword).order_by(SavedPassword.account_id)))
        counts = {}
        for r in pw:
            name = r.account.name if r.account else "Any account"
            counts[name] = counts.get(name, 0) + 1
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "active": "/settings",
                "owner": settings_store.get("owner_name", ""),
                "full_name": settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""),
                "db_path": config.DB_PATH,
                "msg": msg,
                "error": error,
                "pw_counts": counts,
                "n_txn": s.scalar(select(func.count()).select_from(Transaction)),
                "backups": [p.name for p in backup_svc.list_backups()][:30],
                "rates": {c: settings_store.get(f"fx:{c}", "") for c in fx.CURRENCIES if c != "INR"},
            },
        )


@router.post("/settings/profile")
def save_profile(name: str = Form(...), full_name: str = Form("")):
    if name.strip():
        settings_store.set("owner_name", name.strip())
    settings_store.set("owner_full_name", " ".join(full_name.split()))
    return RedirectResponse("/settings?msg=Profile+saved.", status_code=303)


@router.post("/settings/passwords/clear")
def clear_passwords():
    with session_scope() as s:
        for r in s.scalars(select(SavedPassword)):
            s.delete(r)
    return RedirectResponse("/settings?msg=Saved+statement+passwords+deleted.", status_code=303)


@router.post("/settings/start-fresh")
def start_fresh(confirm: str = Form("")):
    if confirm.strip().upper() != "DELETE":
        return RedirectResponse("/settings?error=Type+DELETE+to+confirm.", status_code=303)
    with session_scope() as s:
        for t in s.scalars(select(Transaction)):
            s.delete(t)
        for b in s.scalars(select(ImportBatch)):
            s.delete(b)
    return RedirectResponse(
        "/settings?msg=All+transactions+and+imports+deleted.+Accounts+and+settings+kept.", status_code=303
    )


@router.post("/settings/pin")
def change_pin(request: Request, current: str = Form(...), pin: str = Form(...), confirm: str = Form(...)):
    if not security.verify_pin(current, settings_store.get("pin_hash", "")):
        return RedirectResponse("/settings?error=Current+PIN+is+wrong.", status_code=303)
    error = security.validate_new_pin(pin, confirm)
    if error:
        return RedirectResponse(f"/settings?error={error.replace(' ', '+')}", status_code=303)
    with session_scope() as s:
        vault.rekey(current, pin, list(s.scalars(select(SavedPassword))))
    settings_store.set("pin_hash", security.hash_pin(pin))
    return RedirectResponse("/settings?msg=PIN+changed.", status_code=303)


@router.post("/settings/rates")
async def save_rates(request: Request):
    f = await request.form()
    bad = []
    for c in fx.CURRENCIES:
        text = str(f.get(f"rate_{c}", "")).strip()
        if c == "INR" or not text:
            continue
        try:
            fx_rates.set_rate(c, text)
        except ValueError:
            bad.append(c)
    msg = f"Check the rate for {', '.join(bad)}." if bad else "Exchange rates saved. They apply to totals from now on."
    return RedirectResponse("/settings?" + ("error=" if bad else "msg=") + msg.replace(" ", "+"), status_code=303)


@router.get("/more")
def more_page(request: Request):
    """The rest of the menu, for phone screens (the bottom bar shows Today, Inbox, Money and People)."""
    from pfos import config

    items = [
        ("📈", "Investments", "/investments", "Platforms, holdings, month by month"),
        ("🎯", "Plan", "/plan", "Budgets, goals and your long-term path"),
        ("📊", "Reports", "/reports", "By category, by year, net worth"),
        ("📖", "Money story", "/insights", "Net worth, where the money goes, highlights"),
        ("📄", "Import statements", "/import", "Add this month's PDFs"),
        (
            "🔄",
            "Phone and sync",
            "/settings/phone",
            "Sync with your laptop" if config.DEVICE == "phone" else "Your phone app",
        ),
        ("⚙️", "Settings", "/settings", "Profile, rules, categories, PIN"),
    ]
    if config.DEVICE != "phone":
        items.insert(5, ("🤖", "Local AI", "/ai", "The AI on this laptop, and what it knows"))
    items.append(("💬", "Feedback", "/feedback", "Tell us what to improve"))
    return templates.TemplateResponse(request, "more.html", {"active": "/more", "items": items})
