"""What is left of the old Review page: the redirect to the Inbox, the AI run, rules settings, and the
"+ New category" helpers the Categories page uses."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select

from pfos import settings_store
from pfos.db.models import Category, Rule
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.tagging import ai, engine
from pfos.web.templating import templates

router = APIRouter()


NEW_TYPES = {
    "new|expense": ("expense", "expense"),
    "new|income": ("income", "income"),
    "new|refund": ("refund", "expense"),
}


def _label(s, txn_type, cat_id, cats):
    tt = TXN_TYPES.get(txn_type)
    if not tt:
        return txn_type
    if cat_id and cat_id in cats:
        return cats[cat_id].full_name if txn_type in ("expense", "income") else f"{tt.label} · {cats[cat_id].full_name}"
    return tt.label


def _new_category(s, value: str, name: str, parent: str):
    """'+ New category' chosen on Review: create it (or reuse one with the same name) → 'type|cat_id' (D61)."""
    txn_type, kind = NEW_TYPES[value]
    name = " ".join(name.split())[:60]
    if not name:
        return None
    parent_obj = s.get(Category, int(parent)) if parent.isdigit() else None
    if parent_obj and (parent_obj.kind != kind or parent_obj.parent_id is not None):
        parent_obj = None
    pid = parent_obj.id if parent_obj else None
    c = s.scalar(
        select(Category).where(
            func.lower(Category.name) == name.lower(),
            Category.kind == kind,
            Category.parent_id.is_(None) if pid is None else Category.parent_id == pid,
        )
    )
    if not c:
        top = s.scalar(select(func.max(Category.sort_order))) or 0
        c = Category(name=name, kind=kind, parent_id=pid, sort_order=top + 1)
        s.add(c)
        s.flush()
    elif c.is_hidden:
        c.is_hidden = False
    return f"{txn_type}|{c.id}"


def _parents(s):
    tops = list(
        s.scalars(
            select(Category)
            .where(Category.parent_id.is_(None), Category.is_hidden.is_(False))
            .order_by(Category.sort_order, Category.id)
        )
    )
    return {k: [(c.id, c.name) for c in tops if c.kind == k] for k in ("expense", "income")}


@router.get("/review")
def review_page():
    """The old "All to review" table: every line on it is now an Inbox question (payees to put in a category)."""
    return RedirectResponse("/inbox?g=category", status_code=303)


@router.post("/review/ai/run")
def ai_run():
    engine.start_background()
    return RedirectResponse("/ai", status_code=303)


@router.get("/review/ai/status")
def ai_status():
    st = dict(engine.STATUS)
    return JSONResponse(st)


@router.get("/settings/rules")
def rules_page(request: Request, msg: str = ""):
    with session_scope() as s:
        rules = list(s.scalars(select(Rule).order_by(Rule.times_applied.desc(), Rule.counterparty_name)))
        cats = {c.id: c for c in s.scalars(select(Category))}
        rows = [(r, _label(s, r.txn_type, r.category_id, cats)) for r in rules]
        st = ai.status()
        return templates.TemplateResponse(
            request,
            "rules.html",
            {
                "active": "/settings/rules",
                "rules": rows,
                "msg": msg,
                "ai": st,
                "model": ai.model(),
                "threshold": engine.threshold(),
            },
        )


@router.post("/settings/rules/{rid}/toggle")
def rule_toggle(rid: int):
    with session_scope() as s:
        r = s.get(Rule, rid)
        if r:
            r.is_enabled = not r.is_enabled
    return RedirectResponse("/settings/rules", status_code=303)


@router.post("/settings/rules/{rid}/delete")
def rule_delete(rid: int):
    with session_scope() as s:
        r = s.get(Rule, rid)
        if r:
            s.delete(r)
    return RedirectResponse(
        "/settings/rules?msg=Rule+deleted.+Transactions+already+tagged+keep+their+tags.", status_code=303
    )


@router.post("/settings/ai")
async def ai_settings(request: Request):
    f = await request.form()
    m = (f.get("model") or "").strip()
    if m:
        settings_store.set("ai_model", m)
    try:
        th = float(f.get("threshold", "0.85"))
        settings_store.set("ai_threshold", str(min(0.99, max(0.5, th))))
    except ValueError:
        pass
    return RedirectResponse("/settings/rules?msg=AI+settings+saved.", status_code=303)
