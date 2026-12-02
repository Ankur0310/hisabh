"""What is left of the old Review page: the redirect to the Inbox, the AI run, rules settings, and the
"+ New category" helpers the Categories page uses."""

from urllib.parse import quote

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


RULES_PER_PAGE = 50


@router.get("/settings/rules")
def rules_page(request: Request, msg: str = "", q: str = "", cat: str = "", pg: int = 1):
    """q: words in the payee; cat: a category id, or a type such as "transfer"; pg: the page, RULES_PER_PAGE each."""
    from pfos.db.models import Transaction
    from pfos.web.routes.transactions import setas_options

    with session_scope() as s:
        rules = list(s.scalars(select(Rule).order_by(Rule.times_applied.desc(), Rule.counterparty_name)))
        cats = {c.id: c for c in s.scalars(select(Category))}
        rows = [(r, _label(s, r.txn_type, r.category_id, cats)) for r in rules]
        used = sorted({label for _, label in rows})  # the filter offers only what the rules use
        words = q.strip().lower()
        if words:
            rows = [(r, lb) for r, lb in rows if words in f"{r.counterparty_name} {r.counterparty_key}".lower()]
        if cat:
            rows = [(r, lb) for r, lb in rows if lb == cat]
        pages = max(1, -(-len(rows) // RULES_PER_PAGE))
        pg = min(max(1, pg), pages)
        known = {r.counterparty_key for r in rules}
        payees = [  # payees without a rule yet, most frequent first, to pick from when adding one
            n
            for n, k in s.execute(
                select(Transaction.counterparty_name, Transaction.counterparty_key)
                .where(Transaction.counterparty_key.is_not(None), Transaction.counterparty_name.is_not(None))
                .group_by(Transaction.counterparty_key)
                .order_by(func.count().desc())
                .limit(400)
            ).tuples()
            if k not in known and n
        ]
        st = ai.status()
        return templates.TemplateResponse(
            request,
            "rules.html",
            {
                "active": "/settings/rules",
                "rules": rows[(pg - 1) * RULES_PER_PAGE : pg * RULES_PER_PAGE],
                "n_all": len(rules),
                "n_found": len(rows),
                "used": used,
                "q": q,
                "cat": cat,
                "pg": pg,
                "pages": pages,
                "per_page": RULES_PER_PAGE,
                "setas": setas_options(s),
                "payees": payees,
                "msg": msg,
                "ai": st,
                "model": ai.model(),
                "threshold": engine.threshold(),
            },
        )


@router.post("/settings/rules/add")
async def rule_add(request: Request):
    """A rule you write yourself: this payee, money in or out, always this category (and it sorts past lines now)."""
    from pfos.tagging import learned
    from pfos.tagging.counterparty import _norm

    f = await request.form()
    name = " ".join(str(f.get("payee", "")).split())[:80]
    direction = "in" if f.get("direction") == "in" else "out"
    value = str(f.get("value", ""))
    key = _norm(name)[:40]
    txn_type, _, cid = value.partition("|")
    if not key or txn_type not in TXN_TYPES:
        return RedirectResponse(
            "/settings/rules?msg=" + quote("Write the payee and pick what it becomes."), status_code=303
        )
    with session_scope() as s:
        r = s.scalar(
            select(Rule).where(Rule.counterparty_key == key, Rule.direction == direction, Rule.account_kind == "")
        )
        if r is None:
            r = Rule(counterparty_key=key, counterparty_name=name, direction=direction, account_kind="")
            s.add(r)
        r.txn_type, r.category_id, r.is_enabled = txn_type, int(cid) if cid.isdigit() else None, True
        s.flush()
        n = learned.apply_rule(s, r)
    msg = f"Rule saved for {name}." + (
        f" It sorted {n} past line{'s' if n != 1 else ''} too." if n else " New lines from this payee will follow it."
    )
    return RedirectResponse("/settings/rules?msg=" + quote(msg), status_code=303)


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
