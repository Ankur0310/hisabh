"""M5–M7 screens: Transfers, Investments, Lending, Budgets (+ recurring), Goals, Reports, export, backups."""

import csv
import io
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from pfos import settings_store
from pfos.db.models import Budget, Category, Goal, RecurringItem, Transaction
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.services import accounts as acct_svc
from pfos.services import backup as backup_svc
from pfos.services import budgets as budget_svc
from pfos.services import goals as goal_svc
from pfos.services import imports as import_svc
from pfos.services import investments as inv_svc
from pfos.services import lending as lend_svc
from pfos.services import recurring as rec_svc
from pfos.services import reports as rep_svc
from pfos.services import transfers as tr_svc
from pfos.tagging.counterparty import extract
from pfos.web import forms
from pfos.web.templating import templates

router = APIRouter()


def _go(url, msg):
    return RedirectResponse(f"{url}{'&' if '?' in url else '?'}msg={quote(msg)}", status_code=303)


def _data_to(s):
    cov = import_svc.coverage(s)
    dates = [c["to"] for c in cov.values()]
    return min(dates) if dates else None


# ---------------------------------------------------------------- transfers (M5)
@router.get("/transfers")
def transfers_page(request: Request, msg: str = ""):
    with session_scope() as s:
        sure, maybe = tr_svc.find_pairs(s)
        linked = {}
        for t in s.scalars(
            select(Transaction).where(Transaction.transfer_group_id.is_not(None)).order_by(Transaction.date.desc())
        ):
            linked.setdefault(t.transfer_group_id, []).append(t)
        pairs = []
        for gid, ts in list(linked.items())[:300]:
            o = next((t for t in ts if t.direction == "out"), ts[0])
            i = next((t for t in ts if t.direction == "in"), None)
            pairs.append(dict(gid=gid, out=o, inn=i, imported=all(t.import_id for t in ts)))
        return templates.TemplateResponse(
            request, "transfers.html", {"active": "/accounts", "sure": sure, "maybe": maybe, "pairs": pairs, "msg": msg}
        )


@router.post("/transfers/auto")
def transfers_auto():
    with session_scope() as s:
        r = tr_svc.auto_link(s)
        us = inv_svc.sync_us(s)
        inv_svc.sync_platform_money(s)
        inv_svc.sync_booked_gains(s)
        inv_svc.sync_us_value(s)
        tr_svc.sync_card_payments(s)
    return _go(
        "/transfers",
        f"Linked {r['linked']} transfer pair(s). {r['suggested']} more to confirm below."
        + (f" {us} US-stock payment(s) added to INDmoney US." if us else ""),
    )


@router.post("/transfers/confirm")
async def transfers_confirm(request: Request):
    f = await request.form()
    n = 0
    with session_scope() as s:
        for v in f.getlist("pair"):
            a, _, b = v.partition("-")
            o, i = s.get(Transaction, int(a)), s.get(Transaction, int(b))
            if o and i and not o.transfer_group_id and not i.transfer_group_id:
                tr_svc.link(o, i)
                o.review_status = i.review_status = "reviewed"
                n += 1
    return _go("/transfers", f"Linked {n} pair(s).")


@router.post("/transfers/{gid}/unlink")
def transfers_unlink(gid: str):
    with session_scope() as s:
        n = tr_svc.unlink(s, gid)
    return _go("/transfers", "Unlinked." if n else "That's a manual entry — edit or delete it instead.")


# ---------------------------------------------------------------- investments (M5)
@router.get("/investments")
def investments_page(request: Request, msg: str = "", p: int = 0):
    """p: one platform's account id (its holdings); none: all platforms, month by month."""
    with session_scope() as s:
        bal = acct_svc.balances(s)
        items = inv_svc.summary(s, bal)
        flows = inv_svc.monthly_flows(s)
        cur = next((i for i in items if i["account"].id == p), None)
        if cur is None and flows.get("empty") and items:
            cur = items[0]  # nothing month by month to show: open the first platform
        return templates.TemplateResponse(
            request,
            "investments.html",
            {
                "flows": flows,
                "active": "/investments",
                "items": items,
                "cur": cur,
                "total": sum(i["invested"] for i in items),
                "msg": msg,
                "handle": inv_svc.us_handle(),
                "us_pending": len(inv_svc.us_mirror_candidates(s)),
                "rate": inv_svc.usd_rate(),
            },
        )


@router.post("/investments/us")
async def investments_us(request: Request):
    f = await request.form()
    settings_store.set("us_funding_handle", (f.get("handle") or "").strip())
    rate = str(f.get("rate") or "").strip()
    try:
        if rate and 10 < float(rate) < 1000:
            settings_store.set("usd_inr_rate", rate)
    except ValueError:
        pass
    with session_scope() as s:
        n = inv_svc.sync_us(s)
        inv_svc.sync_us_value(s)
    back = f"/investments?p={f.get('p')}" if str(f.get("p") or "").isdigit() else "/investments"
    return _go(back, f"US stocks updated at ₹{inv_svc.usd_rate():g} per $ ({n} new bank payment(s)).")


# ---------------------------------------------------------------- lending (M5)
@router.get("/lending")
def lending_page(request: Request, msg: str = ""):
    today = date.today()
    with session_scope() as s:
        from pfos.views import ledger_view as lv

        if lv.has_ledger(s):  # the old lending view is replaced by People
            return RedirectResponse("/people", status_code=303)
        ppl = lend_svc.people(s)
        owed = {p["key"] for p in ppl if p["receivable"] > 0}
        repay = lend_svc.possible_repayments(s, owed)
        return templates.TemplateResponse(
            request,
            "lending.html",
            {
                "active": "/lending",
                "people": ppl,
                "repay": repay,
                "msg": msg,
                "rec": sum(max(0, p["receivable"]) for p in ppl),
                "pay": sum(max(0, p["payable"]) for p in ppl),
                "overdue": {p["key"] for p in ppl if lend_svc.overdue(p, today)},
                "accounts": acct_svc.list_accounts(s),
                "today": today.isoformat(),
            },
        )


@router.post("/lending/add")
async def lending_add(request: Request):
    f = await request.form()
    try:
        name = (f.get("person") or "").strip()
        if not name:
            raise forms.FormError("Enter the person's name.")
        kind = f.get("kind")
        if kind not in lend_svc.LEND_TYPES:
            raise forms.FormError("Choose what happened.")
        amount, d = forms.amount(f.get("amount", "")), forms.iso_date(f.get("date", ""))
        acct = forms.optional_int(f.get("account_id", ""))
        if not acct:
            raise forms.FormError("Choose the account the money moved through.")
    except forms.FormError as e:
        return _go("/lending", str(e))
    cp = extract(f"UPI/{name}/")
    with session_scope() as s:
        s.add(
            Transaction(
                account_id=acct,
                date=d,
                amount_paise=amount,
                direction=TXN_TYPES[kind].direction,
                txn_type=kind,
                description=name,
                counterparty_key=cp.key,
                counterparty_name=name,
                counterparty_kind="person",
                tag_source="manual",
                review_status="reviewed",
                note=(f.get("note") or "").strip(),
                payment_method="other",
            )
        )
    return _go("/lending", "Saved.")


@router.post("/lending/repayments")
async def lending_repayments(request: Request):
    f = await request.form()
    n = 0
    with session_scope() as s:
        for tid in f.getlist("ids"):
            t = s.get(Transaction, int(tid))
            if t and t.direction == "in":
                t.txn_type, t.category_id = "lent_repayment", None
                t.review_status, t.tag_source = "reviewed", "owner"
                n += 1
    return _go("/lending", f"Marked {n} repayment(s).")


# ---------------------------------------------------------------- budgets + recurring (M6)
def _month(month: str):
    today = date.today()
    try:
        y, m = (int(x) for x in month.split("-")) if month else (today.year, today.month)
        return y, m
    except ValueError:
        return today.year, today.month


@router.get("/budgets")
def budgets_page(request: Request, month: str = "", msg: str = ""):
    y, m = _month(month)
    start, end = rep_svc.month_bounds(y, m)
    with session_scope() as s:
        txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
        prog = budget_svc.progress(s, txns, start, end)
        cats = [
            c
            for c in s.scalars(
                select(Category)
                .where(Category.kind == "expense", Category.is_hidden.is_(False))
                .order_by(Category.sort_order)
            )
        ]
        recur = rec_svc.status_for_month(s, start)
        sugg = rec_svc.detect(s)
        items = list(s.scalars(select(RecurringItem).order_by(RecurringItem.is_active.desc(), RecurringItem.name)))
        months = sorted({(t.date.year, t.date.month) for t in txns}, reverse=True)[:24]
        return templates.TemplateResponse(
            request,
            "budgets.html",
            {
                "active": "/budgets",
                "prog": prog,
                "cats": cats,
                "recur": recur,
                "sugg": sugg,
                "items": items,
                "msg": msg,
                "sel": start,
                "months": [date(a, b, 1) for a, b in months],
                "data_to": _data_to(s),
                "types": TXN_TYPES,
                "catmap": {c.id: c for c in s.scalars(select(Category))},
            },
        )


@router.post("/budgets/save")
async def budgets_save(request: Request):
    f = await request.form()
    with session_scope() as s:
        existing = {b.category_id: b for b in s.scalars(select(Budget))}
        for k, v in f.items():
            if not k.startswith("b_"):
                continue
            cid = None if k == "b_all" else int(k[2:])
            v = (v or "").strip()
            if not v:
                if cid in existing:
                    s.delete(existing[cid])
                continue
            try:
                amt = forms.amount(v, "Budget")
            except forms.FormError as e:
                return _go("/budgets", str(e))
            if cid in existing:
                existing[cid].amount_paise = amt
            else:
                s.add(Budget(category_id=cid, amount_paise=amt))
    return _go("/budgets", "Budgets saved. They apply to every month.")


@router.post("/recurring/add")
async def recurring_add(request: Request):
    f = await request.form()
    with session_scope() as s:
        for v in f.getlist("pick"):
            key, direction, acct, txn_type, cat, amount, freq, day, name = v.split("|", 8)
            s.add(
                RecurringItem(
                    name=name,
                    counterparty_key=key,
                    direction=direction,
                    account_id=int(acct) if acct.isdigit() else None,
                    txn_type=txn_type,
                    category_id=int(cat) if cat.isdigit() else None,
                    amount_paise=int(amount),
                    frequency=freq,
                    day=int(day),
                )
            )
    return _go("/budgets#recurring", "Recurring item(s) saved.")


@router.post("/recurring/{rid}/toggle")
def recurring_toggle(rid: int):
    with session_scope() as s:
        r = s.get(RecurringItem, rid)
        if r:
            r.is_active = not r.is_active
    return RedirectResponse("/budgets#recurring", status_code=303)


@router.post("/recurring/{rid}/delete")
def recurring_delete(rid: int):
    with session_scope() as s:
        r = s.get(RecurringItem, rid)
        if r:
            s.delete(r)
    return RedirectResponse("/budgets#recurring", status_code=303)


# ---------------------------------------------------------------- goals (M6)
@router.get("/goals")
def goals_page(request: Request, msg: str = ""):
    with session_scope() as s:
        bal = acct_svc.balances(s)
        goals = [(g, goal_svc.progress(g, bal)) for g in s.scalars(select(Goal).order_by(Goal.target_date))]
        return templates.TemplateResponse(
            request,
            "goals.html",
            {"active": "/goals", "goals": goals, "accounts": acct_svc.list_accounts(s), "bal": bal, "msg": msg},
        )


@router.post("/goals/save")
async def goals_save(request: Request):
    f = await request.form()
    try:
        name = (f.get("name") or "").strip()
        if not name:
            raise forms.FormError("Enter a goal name.")
        target = forms.amount(f.get("target", ""), "Target")
        tdate = forms.iso_date(f.get("target_date")) if f.get("target_date") else None
        manual = forms.amount(f.get("manual", "0") or "0", "Saved outside linked accounts", allow_zero=True)
    except forms.FormError as e:
        return _go("/goals", str(e))
    gid = forms.optional_int(f.get("id", ""))
    with session_scope() as s:
        g = s.get(Goal, gid) if gid else Goal(name=name, target_paise=target)
        g.name, g.target_paise, g.target_date, g.manual_paise = name, target, tdate, manual
        g.account_ids = ",".join(x for x in f.getlist("accounts") if x.isdigit())
        g.note = (f.get("note") or "").strip()
        s.add(g)
    return _go("/goals", "Goal saved.")


@router.post("/goals/{gid}/delete")
def goals_delete(gid: int):
    with session_scope() as s:
        g = s.get(Goal, gid)
        if g:
            s.delete(g)
    return _go("/goals", "Goal deleted.")


# ---------------------------------------------------------------- reports (M7)
@router.get("/reports")
def reports_page(request: Request, view: str = "monthly", month: str = "", fy: str = "", cat: str = ""):
    today = date.today()
    with session_scope() as s:
        txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
        accts = acct_svc.list_accounts(s)
        data_to = _data_to(s)
        months = sorted({(t.date.year, t.date.month) for t in txns}, reverse=True)
        ctx = {
            "active": "/reports",
            "view": view,
            "data_to": data_to,
            "today": today,
            "months": [date(a, b, 1) for a, b in months[:36]],
        }
        if view == "yearly":
            fys = sorted({(t.date.year if t.date.month >= 4 else t.date.year - 1) for t in txns}, reverse=True) or [
                today.year
            ]
            fy_y = int(fy) if fy.isdigit() else fys[0]
            rows = rep_svc.yearly(txns, fy_y)
            ctx.update(
                rows=rows,
                fy=fy_y,
                fys=fys,
                total={k: sum(r[k] for r in rows) for k in ("income", "expenses", "savings")},
            )
        elif view == "category":
            cats = [
                c
                for c in s.scalars(
                    select(Category).where(Category.parent_id.is_(None)).order_by(Category.kind, Category.sort_order)
                )
            ]
            cid = int(cat) if cat.isdigit() else next((c.id for c in cats if c.kind == "expense"), cats[0].id)
            ctx.update(cats=cats, cid=cid, **rep_svc.category_series(s, txns, cid))
        elif view == "networth":
            ctx.update(hist=rep_svc.networth_history(accts, txns, 12, today, data_to))
        else:
            y, m = _month(month) if month else ((months[0]) if months else (today.year, today.month))
            ctx.update(
                rep=rep_svc.monthly(s, txns, y, m),
                sel=date(y, m, 1),
                incomplete=bool(data_to and rep_svc.month_bounds(y, m)[1] > data_to),
            )
        return templates.TemplateResponse(request, "reports.html", ctx)


# ---------------------------------------------------------------- export + backup (M7)
@router.get("/transactions/export.csv")
def export_csv(start: str = "", end: str = "", account: str = ""):
    with session_scope() as s:
        q = select(Transaction).order_by(Transaction.date, Transaction.id)
        if start:
            q = q.where(Transaction.date >= forms.iso_date(start))
        if end:
            q = q.where(Transaction.date <= forms.iso_date(end))
        if account.isdigit():
            q = q.where(Transaction.account_id == int(account))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(
            [
                "date",
                "account",
                "direction",
                "amount",
                "type",
                "category",
                "payee",
                "description",
                "statement_text",
                "payment_method",
                "reference",
                "tags",
                "note",
                "review_status",
                "tag_source",
            ]
        )
        for t in s.scalars(q):
            w.writerow(
                [
                    t.date.isoformat(),
                    t.account.name,
                    t.direction,
                    f"{t.amount_paise / 100:.2f}",
                    t.txn_type,
                    t.category.full_name if t.category else ("split" if t.splits else ""),
                    t.counterparty_name,
                    t.description,
                    t.raw_narration,
                    t.payment_method,
                    t.reference,
                    ";".join(x.name for x in t.tags),
                    t.note,
                    t.review_status,
                    t.tag_source,
                ]
            )
        data = buf.getvalue()
    return StreamingResponse(
        iter([data]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=transactions-{date.today()}.csv"},
    )


@router.post("/settings/backup")
def make_backup():
    p = backup_svc.make_backup()
    return _go("/settings", f"Backup saved: {p.name}")


@router.post("/settings/restore")
async def restore_backup(request: Request):
    f = await request.form()
    if (f.get("confirm") or "").strip().upper() != "RESTORE":
        return _go("/settings", "Type RESTORE to confirm.")
    try:
        safety = backup_svc.restore(f.get("name", ""))
    except FileNotFoundError:
        return _go("/settings", "Backup not found.")
    return _go("/settings", f"Restored. Your previous data was saved as {safety.name}.")


# ---------------------------------------------------------------- my plan (D76)
@router.get("/plan")
def plan_page(request: Request, msg: str = ""):
    from pfos.services import plan as plan_svc

    with session_scope() as s:
        d = plan_svc.build(s)
        return templates.TemplateResponse(request, "plan.html", {"active": "/plan", "d": d, "msg": msg})


@router.post("/plan/edit")
async def plan_edit(request: Request):
    from pfos.services import plan as plan_svc

    f = await request.form()
    p = plan_svc.load()
    for i, b in enumerate(p.get("budgets", [])):
        v = str(f.get(f"b_{i}", "")).replace(",", "").strip()
        if b.get("yearly") is not None:
            b["yearly"] = int(float(v) * 100) if v else None
        else:
            b["monthly"] = int(float(v) * 100) if v else None
    for i, g in enumerate(p.get("invest", [])):
        v = str(f.get(f"i_{i}", "")).replace(",", "").strip()
        g["monthly"] = int(float(v) * 100) if v else 0
    for i, a in enumerate(p.get("actions", [])):
        a["done"] = f.get(f"a_{i}") == "1"
    plan_svc.save(p)
    return _go("/plan", "Plan saved.")
