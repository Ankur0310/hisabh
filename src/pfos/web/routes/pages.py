"""Overview, settings and placeholder pages."""

from datetime import date, timedelta

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from pfos import config, security, settings_store
from pfos.db.models import Category, ImportBatch, SavedPassword, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
from pfos.domain.types import LIABILITY_KINDS
from pfos.services import accounts as acct_svc
from pfos.services import backup as backup_svc
from pfos.services import budgets as budget_svc
from pfos.services import imports as import_svc
from pfos.services import recurring as rec_svc
from pfos.services import vault
from pfos.web.templating import NAV, templates

router = APIRouter()


@router.get("/")
def overview(request: Request, month: str = ""):
    today = date.today()
    with session_scope() as s:
        accts = acct_svc.list_accounts(s)
        txns = list(s.scalars(select(Transaction)))
        months = sorted({(t.date.year, t.date.month) for t in txns}, reverse=True) or [(today.year, today.month)]
        try:
            y, m = (int(x) for x in month.split("-")) if month else months[0]
        except ValueError:
            y, m = months[0]
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        month_totals = calc.income_and_expenses(txns, start, end)
        nw = calc.net_worth(accts, txns)
        bal = acct_svc.balances(s, accts)
        cats = {c.id: c for c in s.scalars(select(Category))}
        top = sorted(
            (
                (cats[cid].full_name, amt)
                for cid, amt in month_totals["by_category"].items()
                if amt > 0 and cid in cats and cats[cid].kind == "expense"
            ),
            key=lambda x: -x[1],
        )[:6]
        uncl = [t for t in txns if t.txn_type == "unclassified"]
        review = sum(1 for t in txns if t.review_status == "needs_review")
        cov = import_svc.coverage(s)
        cov_dates = [c["to"] for c in cov.values()]
        budget = budget_svc.progress(s, txns, start, end)
        expected = [r for r in rec_svc.status_for_month(s, start) if r["state"] != "seen"]
        return templates.TemplateResponse(
            request,
            "overview.html",
            {
                "budget": budget,
                "expected": expected,
                "uncl_n": len(uncl),
                "uncl_in": sum(t.amount_paise for t in uncl if t.direction == "in"),
                "uncl_out": sum(t.amount_paise for t in uncl if t.direction == "out"),
                "review_n": review,
                "cov": cov,
                "data_to": min(cov_dates) if cov_dates else None,
                "active": "/",
                "owner": settings_store.get("owner_name", ""),
                "month": month_totals,
                "nw": nw,
                "months": [date(a, b, 1) for a, b in months],
                "sel": start,
                "accounts": accts,
                "bal": bal,
                "top": top,
                "month_label": start.strftime("%B %Y"),
                "liability": LIABILITY_KINDS,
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


def _placeholder(path, label):
    def page(request: Request):
        return templates.TemplateResponse(request, "coming_soon.html", {"active": path, "label": label})

    return page


for label, path, ready in NAV:
    if not ready:
        router.add_api_route(path, _placeholder(path, label), methods=["GET"])
