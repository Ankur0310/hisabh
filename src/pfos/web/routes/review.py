"""Review page: transactions needing a decision, grouped by payee + direction, one Save (D34 style)."""

from collections import Counter, defaultdict
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, or_, select

from pfos import settings_store
from pfos.db.models import Category, Rule, Transaction
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.tagging import ai, engine, learned
from pfos.web.routes.transactions import _apply_setas, setas_options
from pfos.web.templating import templates

router = APIRouter()
MAX_GROUPS = 150


def _needs_attention(s):
    q = select(Transaction).where(
        Transaction.transfer_group_id.is_(None),
        or_(Transaction.review_status == "needs_review", Transaction.txn_type == "unclassified"),
    )
    return list(s.scalars(q.order_by(Transaction.date.desc())))


def _label(s, txn_type, cat_id, cats):
    tt = TXN_TYPES.get(txn_type)
    if not tt:
        return txn_type
    if cat_id and cat_id in cats:
        return cats[cat_id].full_name if txn_type in ("expense", "income") else f"{tt.label} · {cats[cat_id].full_name}"
    return tt.label


NEW_TYPES = {
    "new|expense": ("expense", "expense"),
    "new|income": ("income", "income"),
    "new|refund": ("refund", "expense"),
}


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
def review_page(request: Request, msg: str = ""):
    with session_scope() as s:
        cats = {c.id: c for c in s.scalars(select(Category))}
        rows = _needs_attention(s)
        groups = defaultdict(list)
        for t in rows:
            learned.fill_counterparty(t)
            groups[(t.counterparty_key or f"id{t.id}", t.direction)].append(t)
        out = []
        for (key, direction), ts in groups.items():
            sugg = Counter(t.ai_suggestion.rsplit("|", 1)[0] for t in ts if t.ai_suggestion)
            best = sugg.most_common(1)[0][0] if sugg else ""
            conf = (
                max(
                    (
                        float(t.ai_suggestion.rsplit("|", 1)[1])
                        for t in ts
                        if t.ai_suggestion and t.ai_suggestion.rsplit("|", 1)[0] == best
                    ),
                    default=0,
                )
                if best
                else 0
            )
            cur = Counter(f"{t.txn_type}|{t.category_id or ''}" for t in ts).most_common(1)[0][0]
            ct, cc = cur.split("|")
            st, sc = best.split("|") if best else ("", "")
            out.append(
                dict(
                    key=key,
                    dir=direction,
                    rows=ts,
                    n=len(ts),
                    total=sum(t.amount_paise for t in ts),
                    name=ts[0].counterparty_name or ts[0].raw_narration[:40],
                    kind=ts[0].counterparty_kind,
                    first=min(t.date for t in ts),
                    last=max(t.date for t in ts),
                    accounts=sorted({t.account.name for t in ts}),
                    samples=[t.raw_narration for t in ts[:2]],
                    current=_label(s, ct, int(cc) if cc else None, cats),
                    suggestion=best,
                    suggestion_label=_label(s, st, int(sc) if sc else None, cats) if best else "",
                    conf=conf,
                    big_person=ts[0].counterparty_kind == "person"
                    and direction == "out"
                    and any(t.amount_paise >= 3_000_00 for t in ts),
                )
            )
        out.sort(key=lambda g: (-g["n"], -g["total"]))
        total_imported = s.query(Transaction).filter(Transaction.import_id.is_not(None)).count()
        auto = (
            s.query(Transaction)
            .filter(
                Transaction.import_id.is_not(None),
                Transaction.review_status != "needs_review",
                Transaction.txn_type != "unclassified",
            )
            .count()
        )
        n_rules = s.query(Rule).count()
        return templates.TemplateResponse(
            request,
            "review.html",
            {
                "active": "/review",
                "groups": out[:MAX_GROUPS],
                "more": max(0, len(out) - MAX_GROUPS),
                "n_rows": len(rows),
                "n_groups": len(out),
                "setas": setas_options(s),
                "msg": msg,
                "parents": _parents(s),
                "auto_pct": round(100 * auto / total_imported) if total_imported else None,
                "n_rules": n_rules,
                "ai": engine.STATUS,
                "ai_model": ai.model(),
                "pending_ai": len(engine._candidates(s)),
            },
        )


@router.post("/review")
async def review_save(request: Request):
    f = await request.form()
    n = similar = skipped = created = 0
    with session_scope() as s:
        idx = sorted({k.split("_", 1)[1] for k in f.keys() if k.startswith("g_")})
        for i in idx:
            value, key = f.get(f"g_{i}", ""), f.get(f"k_{i}", "")
            if not value or "|" not in key:
                continue
            if value in NEW_TYPES:
                before = s.scalar(select(func.count()).select_from(Category))
                value = _new_category(s, value, f.get(f"nc_{i}", ""), f.get(f"np_{i}", ""))
                if not value:
                    skipped += 1
                    continue
                created += s.scalar(select(func.count()).select_from(Category)) - before
            ckey, direction = key.rsplit("|", 1)
            ids = [int(x) for x in f.get(f"ids_{i}", "").split(",") if x.isdigit()]
            first = None
            for tid in ids:
                t = s.get(Transaction, tid)
                if not t or t.direction != direction:
                    continue
                if value == "keep":
                    t.review_status, t.tag_source = "reviewed", "owner"
                    n += 1
                    first = first or t
                elif _apply_setas(s, t, value):
                    n += 1
                    first = first or t
                else:
                    skipped += 1
            s.flush()
            if first and f.get(f"r_{i}") == "1":
                similar += learned.learn(s, first)
    msg = (
        (f"Added {created} new categor{'y' if created == 1 else 'ies'}. " if created else "")
        + f"Saved {n} transaction(s)."
        + (f" Rules also updated {similar} more." if similar else "")
        + (f" {skipped} skipped." if skipped else "")
    )
    return RedirectResponse(f"/review?msg={quote(msg)}", status_code=303)


@router.post("/review/ai/run")
def ai_run():
    engine.start_background()
    return RedirectResponse("/review", status_code=303)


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
                "active": "/settings",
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
