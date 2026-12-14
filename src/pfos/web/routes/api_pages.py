"""JSON for the new screens: each endpoint returns what the old page showed, as plain data.

Amounts stay in paise here (as the services keep them); the screens divide by 100. Saving still goes through
the old form handlers (POST, then a redirect with ?msg=), so each change is made in one place.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections import Counter
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import selectinload

from pfos import config, settings_store
from pfos.db.models import Category, Transaction
from pfos.db.session import session_scope

router = APIRouter(prefix="/api/v1")


def plain(x: Any, depth: int = 0) -> Any:
    """Dates, dataclasses, ORM rows (their columns only), tuples and sets, as JSON-ready values."""
    if depth > 8:
        return None
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, (dt.date, dt.datetime)):
        return x.isoformat()
    if isinstance(x, dict):
        return {str(k): plain(v, depth + 1) for k, v in x.items()}
    if isinstance(x, (list, tuple, set, frozenset)):
        return [plain(v, depth + 1) for v in x]
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        out = {f.name: plain(getattr(x, f.name), depth + 1) for f in dataclasses.fields(x)}
        for name in ("label", "full_name"):
            if hasattr(type(x), name) and isinstance(getattr(type(x), name), property):
                out[name] = plain(getattr(x, name), depth + 1)
        return out
    try:
        mapper = inspect(x).mapper
    except Exception:  # noqa: BLE001 — not an ORM row
        mapper = None
    if mapper is not None:
        out = {c.key: plain(getattr(x, c.key), depth + 1) for c in mapper.column_attrs}
        if hasattr(x, "full_name"):
            out["full_name"] = x.full_name
        return out
    return str(x)


def _month_of(month: str) -> tuple[int, int] | None:
    try:
        y, m = (int(v) for v in month.split("-"))
        return y, m
    except ValueError:
        return None


@router.get("/today")
def today(month: str = "") -> dict:
    from pfos.services import imports as import_svc
    from pfos.views import inbox as inbox_view
    from pfos.views import ledger_view as lv
    from pfos.web.routes.inbox import queue
    from pfos.web.routes.pages import _ledger_today

    t0 = dt.date.today()
    with session_scope() as s:
        months = sorted({(d.year, d.month) for (d,) in s.execute(select(Transaction.date))}, reverse=True) or [
            (t0.year, t0.month)
        ]
        y, m = _month_of(month) or months[0]
        start = dt.date(y, m, 1)
        end = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
        if not lv.has_ledger(s):
            return {"empty": True, "owner": settings_store.get("owner_name", "")}
        d = _ledger_today(s, start, end)
        items = queue(s)
        cov = import_svc.coverage(s)
        cov_dates = [c["to"] for c in cov.values() if c.get("to")]
        spent = sum(v for _, v in d["spend"])
        kept = d["income"] - spent - d["invested"] - d.get("repaid", 0)
        needs = Counter(inbox_view.family(i.kind) for i in items)
        return plain(
            {
                "empty": False,
                "owner": settings_store.get("owner_name", ""),
                "months": [f"{a:04d}-{b:02d}" for a, b in months[:24]],
                "month": f"{y:04d}-{m:02d}",
                "monthLabel": start.strftime("%B %Y"),
                "income": d["income"],
                "spend": d["spend"],
                "spent": spent,
                "invested": d["invested"],
                "repaid": d.get("repaid", 0),
                "kept": kept,
                "trend": d["trend"][-6:],
                "accounts": d["accounts"],
                "total": d["total"],
                "owed": d["owed"],
                "owe": d["owe"],
                "people": d["people"],
                "questions": len(items),
                "needs": [
                    {"kind": k, "label": inbox_view.GROUPS.get(k, k), "count": n} for k, n in needs.most_common()
                ],
                "dataTo": min(cov_dates) if cov_dates else None,
            }
        )


@router.get("/people")
def people_json() -> dict:
    from pfos.people import service as people

    with session_scope() as s:
        vs = people.views(s)
        vs.sort(key=lambda v: (-(v.owes_me > 0 or v.i_owe > 0), -max(v.owes_me, v.i_owe), v.person.name.lower()))
        return plain(
            {
                "people": [
                    {
                        "key": v.person.key,
                        "name": v.person.name,
                        "owesMe": v.owes_me,
                        "iOwe": v.i_owe,
                        "openItems": v.open_items,
                        "upis": v.upis,
                        "names": v.names,
                        "lines": [
                            {"date": d, "account": a, "amount": amt, "text": text} for d, a, amt, text in v.lines[:200]
                        ],
                        "moreLines": max(0, len(v.lines) - 200),
                    }
                    for v in vs
                ],
                "owesMe": sum(v.owes_me for v in vs if v.owes_me > 0),
                "iOwe": sum(v.i_owe for v in vs if v.i_owe > 0),
            }
        )


@router.get("/investments")
def investments_json() -> dict:
    from pfos.services import accounts as acct_svc
    from pfos.services import investments as inv_svc

    with session_scope() as s:
        bal = acct_svc.balances(s)
        items = inv_svc.summary(s, bal)
        flows = inv_svc.monthly_flows(s)
        return plain(
            {
                "items": [{**i, "account": {"id": i["account"].id, "name": i["account"].name}} for i in items],
                "flows": flows,
                "total": sum(i["invested"] for i in items),
                "handle": inv_svc.us_handle(),
                "usPending": len(inv_svc.us_mirror_candidates(s)),
                "rate": inv_svc.usd_rate(),
            }
        )


@router.get("/budgets")
def budgets_json(month: str = "") -> dict:
    from pfos.db.models import RecurringItem
    from pfos.services import budgets as budget_svc
    from pfos.services import recurring as rec_svc
    from pfos.services import reports as rep_svc
    from pfos.web.routes.planning import _data_to, _month

    with session_scope() as s:
        txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
        latest = max((t.date for t in txns), default=dt.date.today())
        y, m = _month(month) if month else (latest.year, latest.month)
        start, end = rep_svc.month_bounds(y, m)
        prog = budget_svc.progress(s, txns, start, end)
        cats = list(
            s.scalars(
                select(Category)
                .where(Category.kind == "expense", Category.is_hidden.is_(False))
                .order_by(Category.sort_order)
            )
        )
        catmap = {c.id: c.full_name for c in s.scalars(select(Category))}
        recur = rec_svc.status_for_month(s, start)
        sugg = rec_svc.detect(s)
        items = list(s.scalars(select(RecurringItem).order_by(RecurringItem.is_active.desc(), RecurringItem.name)))
        months = sorted({(t.date.year, t.date.month) for t in txns}, reverse=True)[:24]
        return plain(
            {
                "month": f"{y:04d}-{m:02d}",
                "months": [f"{a:04d}-{b:02d}" for a, b in months],
                "progress": prog,
                "categories": [
                    {"id": c.id, "name": c.full_name, "parent": c.parent_id} for c in cats if c.parent_id is None
                ],
                "recur": recur,
                "suggestions": sugg,
                "items": [{**plain(i), "category": catmap.get(i.category_id or -1, "")} for i in items],
                "dataTo": _data_to(s),
            }
        )


@router.get("/goals")
def goals_json() -> dict:
    from pfos.db.models import Goal
    from pfos.services import accounts as acct_svc
    from pfos.services import goals as goal_svc

    with session_scope() as s:
        bal = acct_svc.balances(s)
        goals = [(g, goal_svc.progress(g, bal)) for g in s.scalars(select(Goal).order_by(Goal.target_date))]
        return plain(
            {
                "goals": [{**plain(g), "progress": p} for g, p in goals],
                "accounts": [
                    {"id": a.id, "name": a.name, "kind": a.kind, "balance": bal.get(a.id, 0)}
                    for a in acct_svc.list_accounts(s)
                ],
            }
        )


@router.get("/plan")
def plan_json() -> dict:
    from pfos.services import plan as plan_svc

    with session_scope() as s:
        return plain(plan_svc.build(s))


@router.get("/reports")
def reports_json(view: str = "monthly", month: str = "", fy: str = "", cat: str = "") -> dict:
    from pfos.services import accounts as acct_svc
    from pfos.services import reports as rep_svc
    from pfos.web.routes.planning import _data_to, _month

    today_ = dt.date.today()
    with session_scope() as s:
        txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
        accts = acct_svc.list_accounts(s)
        data_to = _data_to(s)
        months = sorted({(t.date.year, t.date.month) for t in txns}, reverse=True)
        out: dict[str, Any] = {
            "view": view,
            "dataTo": data_to,
            "months": [f"{a:04d}-{b:02d}" for a, b in months[:36]],
        }
        if view == "yearly":
            fys = sorted({(t.date.year if t.date.month >= 4 else t.date.year - 1) for t in txns}, reverse=True) or [
                today_.year
            ]
            fy_y = int(fy) if fy.isdigit() else fys[0]
            rows = rep_svc.yearly(txns, fy_y)
            out.update(
                rows=rows,
                fy=fy_y,
                fys=fys,
                total={k: sum(r[k] for r in rows) for k in ("income", "expenses", "savings")},
            )
        elif view == "category":
            cats = list(
                s.scalars(
                    select(Category).where(Category.parent_id.is_(None)).order_by(Category.kind, Category.sort_order)
                )
            )
            cid = int(cat) if cat.isdigit() else next((c.id for c in cats if c.kind == "expense"), cats[0].id)
            out.update(
                cats=[{"id": c.id, "name": c.name, "kind": c.kind} for c in cats],
                cid=cid,
                **rep_svc.category_series(s, txns, cid),
            )
        elif view == "networth":
            out.update(hist=rep_svc.networth_history(accts, txns, 12, today_, data_to))
        else:
            y, m = _month(month) if month else (months[0] if months else (today_.year, today_.month))
            out.update(
                rep=rep_svc.monthly(s, txns, y, m),
                month=f"{y:04d}-{m:02d}",
                incomplete=bool(data_to and rep_svc.month_bounds(y, m)[1] > data_to),
            )
        return plain(out)


@router.get("/insights")
def insights_json() -> dict:
    from pfos.services import insights

    with session_scope() as s:
        return plain(insights.build(s))


@router.get("/settings")
def settings_json() -> dict:
    from pfos.db.models import SavedPassword
    from pfos.services import backup as backup_svc
    from pfos.services import fx

    with session_scope() as s:
        pw: dict[str, int] = {}
        for r in s.scalars(select(SavedPassword).order_by(SavedPassword.account_id)):
            name = r.account.name if r.account else "Any account"
            pw[name] = pw.get(name, 0) + 1
        return plain(
            {
                "owner": settings_store.get("owner_name", ""),
                "fullName": settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""),
                "device": config.DEVICE,
                "passwords": pw,
                "transactions": s.scalar(select(func.count()).select_from(Transaction)),
                "backups": [p.name for p in backup_svc.list_backups()][:30],
                "rates": {c: settings_store.get(f"fx:{c}", "") for c in fx.CURRENCIES if c != "INR"},
            }
        )


@router.get("/rules")
def rules_json(q: str = "", cat: str = "", page: int = 1) -> dict:
    from pfos.db.models import Rule
    from pfos.web.routes.transactions import setas_options

    per = 50
    with session_scope() as s:
        cats = {c.id: c for c in s.scalars(select(Category))}
        rows = list(s.scalars(select(Rule).order_by(Rule.times_applied.desc(), Rule.id)))
        out = []
        for r in rows:
            c = cats.get(r.category_id) if r.category_id else None
            label = c.full_name if c else r.txn_type.replace("_", " ").capitalize()
            if q and q.lower() not in f"{r.counterparty_name} {r.counterparty_key}".lower():
                continue
            if cat and (c is None or str(c.id) != cat and str(c.parent_id) != cat):
                continue
            out.append({**plain(r), "label": label})
        pages = max(1, -(-len(out) // per))
        page = min(max(1, page), pages)
        return plain(
            {
                "rules": out[(page - 1) * per : page * per],
                "total": len(rows),
                "matching": len(out),
                "page": page,
                "pages": pages,
                "setas": setas_options(s),
                "categories": [
                    {"id": c.id, "name": c.full_name} for c in cats.values() if c.parent_id is None and not c.is_hidden
                ],
            }
        )


@router.get("/categories/all")
def categories_json() -> dict:
    with session_scope() as s:
        cats = list(s.scalars(select(Category).order_by(Category.kind, Category.sort_order, Category.id)))
        counts = dict(
            s.execute(select(Transaction.category_id, func.count()).group_by(Transaction.category_id)).tuples().all()
        )
        tops = [c for c in cats if c.parent_id is None]
        return plain(
            {
                "groups": [
                    {
                        **plain(t),
                        "count": counts.get(t.id, 0),
                        "children": [{**plain(c), "count": counts.get(c.id, 0)} for c in cats if c.parent_id == t.id],
                    }
                    for t in tops
                ]
            }
        )


@router.get("/phone")
def phone_json() -> dict:
    from pfos.services import phone_sync
    from pfos.web.routes.phone import _common

    out = _common()
    if out.get("peer"):  # the pairing holds the key: the screen only needs where the laptop is
        out["peer"] = {"hosts": out["peer"].get("hosts", [])}
    if out["device"] != "phone":
        out.update(
            on=phone_sync.is_on(),
            running=phone_sync.running(),
            allowed=phone_sync.SERVE_ALLOWED,
            port=phone_sync.port(),
            hosts=phone_sync.lan_addresses(),
            firewall=phone_sync.firewall() if phone_sync.is_on() else "",
            # never the key or the token: only what the list shows
            devices=[{k: d.get(k) for k in ("id", "name", "added", "seen")} for d in phone_sync.devices()],
        )
    return plain(out)


@router.post("/phone/pair")
def phone_pair(body: dict) -> dict:
    """A pairing code for a new phone, shown once as a QR code. It holds the phone's key."""
    import json

    from fastapi import HTTPException

    from pfos.services import phone_sync

    if not phone_sync.is_on():
        raise HTTPException(409, "Turn phone sync on first.")
    phone_sync.start()
    qr = phone_sync.pair(str(body.get("name") or "My phone")[:40])
    return {"text": json.dumps(qr, separators=(",", ":")), "hosts": qr.get("hosts", [])}


@router.get("/feedback")
def feedback_info() -> dict:
    from pfos.web.routes.feedback import KINDS, system_line

    return {"kinds": KINDS, "system": system_line()}


@router.post("/feedback")
def feedback_compose(body: dict) -> dict:
    """The note, ready to send as a GitHub issue or an email; nothing is sent from here."""
    from urllib.parse import quote, urlencode

    from pfos.web.routes.feedback import compose

    title, text = compose(
        str(body.get("kind", "idea")), str(body.get("message", "")), str(body.get("page", "")), bool(body.get("system"))
    )
    issue = f"https://github.com/{config.REPO}/issues/new?" + urlencode({"title": title, "body": text})
    mail = f"mailto:{config.FEEDBACK_EMAIL}?subject={quote(title)}&body={quote(text)}" if config.FEEDBACK_EMAIL else ""
    whatsapp = "https://wa.me/?text=" + quote(f"{title}\n\n{text}")  # you pick the chat; needs no GitHub account
    return {"title": title, "body": text, "issue": issue, "mail": mail, "whatsapp": whatsapp}


@router.get("/imports")
def imports_json() -> dict:
    import json

    from pfos.db.models import ImportBatch
    from pfos.services import accounts as acct_svc
    from pfos.services import imports as import_svc
    from pfos.web.routes.imports import MODES, _coverage_grid, sms_days

    with session_scope() as s:
        batches = list(s.scalars(select(ImportBatch).order_by(ImportBatch.id.desc()).limit(30)))
        accts = acct_svc.list_accounts(s)
        cov = import_svc.coverage(s)
        grid_months, grid = _coverage_grid(accts, cov, sms_days=sms_days(s))
        return plain(
            {
                "history": [
                    {**plain(b), "summary": json.loads(b.summary_json or "{}"), "files": len(b.files)} for b in batches
                ],
                "accounts": [{"id": a.id, "name": a.name, "kind": a.kind} for a in accts],
                "modes": MODES,
                "kept": [
                    {"id": f.id, "name": f.original_name, "account": f.account.name} for f in import_svc.kept_files(s)
                ],
                "gridMonths": grid_months,
                "grid": grid,
            }
        )


@router.get("/imports/{mode}")
def import_batch_json(mode: str) -> dict:
    """The open batch for an initial or monthly import: accounts by kind, their files, the reading log."""
    from fastapi import HTTPException

    from pfos.services import accounts as acct_svc
    from pfos.web.routes.imports import MODES, batch_context

    if mode not in MODES:
        raise HTTPException(404, "No such import")
    with session_scope() as s:
        if not acct_svc.list_accounts(s):
            return {"noAccounts": True}
        c = batch_context(s, mode)
        b = c["b"]
        return plain(
            {
                "mode": mode,
                "label": c["mode_label"],
                "batch": {"id": b.id, "status": b.status, "files": len(b.files)},
                "buckets": [
                    {
                        "label": label,
                        "accounts": [
                            {
                                "id": a.id,
                                "name": a.name,
                                "parser": a.source_parser or "",
                                "currency": a.currency,
                                "supported": c["supported"].get(a.id, False),
                                "files": [
                                    {
                                        "id": f.id,
                                        "name": f.original_name,
                                        "status": f.status,
                                        "error": f.error or "",
                                        "rows": f.n_rows or 0,
                                        "duplicates": f.n_duplicate or 0,
                                        "from": f.period_from,
                                        "to": f.period_to,
                                    }
                                    for f in c["files"].get(a.id, [])
                                ],
                            }
                            for a in items
                        ],
                    }
                    for label, items in c["buckets"]
                ],
                "log": c["log"],
                "toRead": c["to_read"],
                "summary": c["summary"],
            }
        )
