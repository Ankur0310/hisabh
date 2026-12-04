"""What is left of the old Review page: the redirect to the Inbox, the AI run, rules settings, and the
"+ New category" helpers the Categories page uses."""

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from pfos.db.models import Category, Rule
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES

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
