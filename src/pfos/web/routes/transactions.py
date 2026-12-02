"""Transactions: list with filters, manual add, edit, delete."""

import re
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select

from pfos.db.models import Category, Tag, Transaction
from pfos.db.session import session_scope
from pfos.domain.types import PAIR_TYPES, PAYMENT_METHODS, TXN_TYPES
from pfos.services import accounts as acct_svc
from pfos.services import transactions as svc
from pfos.tagging import learned
from pfos.web import forms
from pfos.web.templating import templates

router = APIRouter(prefix="/transactions")

# "Set as" choices for bulk editing imported/one-sided rows: value = "<type>|<category id or ''>"
OUT_TYPES = [
    ("transfer", "Transfer (own accounts / card bill)"),
    ("investment", "Investment"),
    ("lent", "Money lent"),
    ("borrowed_repayment", "Repaid a loan (to a person)"),
    ("emi_adjustment", "EMI adjustment"),
    ("unclassified", "Not yet classified"),
]
IN_TYPES = [
    ("transfer", "Transfer (own accounts)"),
    ("investment_withdrawal", "Investment withdrawal"),
    ("lent_repayment", "Repayment received"),
    ("borrowed", "Money borrowed"),
    ("emi_adjustment", "EMI adjustment"),
    ("unclassified", "Not yet classified"),
]


def setas_options(s):
    cats = categories(s)
    out = [
        ("Expense", [(f"expense|{c.id}", c.full_name) for c in cats["expense"]]),
        ("Fee / charge", [(f"fee|{c.id}", c.full_name) for c in cats["expense"] if c.full_name.startswith("Fees")]),
        ("Other", [(f"{k}|", label) for k, label in OUT_TYPES]),
    ]
    inn = [
        ("Income", [(f"income|{c.id}", c.full_name) for c in cats["income"]]),
        ("Refund (reduces spending)", [(f"refund|{c.id}", c.full_name) for c in cats["expense"]]),
        ("Other", [(f"{k}|", label) for k, label in IN_TYPES]),
    ]
    return {"out": out, "in": inn}


def safe_next(nxt: str, default="/transactions") -> str:
    return nxt if nxt and nxt.startswith("/transactions") and "//" not in nxt else default


def _apply_setas(s, t: Transaction, value: str) -> bool:
    """Set type/category on one row from a 'type|cat' value. Returns True if changed."""
    if t.transfer_group_id or "|" not in value:
        return False  # manual two-sided entries are edited on their own page
    txn_type, cat = value.split("|", 1)
    if txn_type not in TXN_TYPES:
        return False
    tt = TXN_TYPES[txn_type]
    cid = int(cat) if cat.isdigit() else None
    if tt.category_kind:
        c = s.get(Category, cid) if cid else None
        if not c or c.kind != tt.category_kind:
            return False
    else:
        cid = None
    allowed_out = {"expense", "fee", *(k for k, _ in OUT_TYPES)}
    allowed_in = {"income", "refund", *(k for k, _ in IN_TYPES)}
    if txn_type not in (allowed_out if t.direction == "out" else allowed_in):
        return False
    if t.txn_type == txn_type and t.category_id == cid and not t.splits and t.review_status != "needs_review":
        return False
    t.txn_type, t.category_id = txn_type, cid
    t.splits = []
    t.review_status, t.tag_source, t.tag_confidence = "reviewed", "owner", 1.0
    return True


@router.post("/bulk")
async def bulk_save(request: Request):
    f = await request.form()
    nxt = safe_next(f.get("next", ""))
    bulk_value = f.get("bulk_set", "")
    selected = {int(i) for i in f.getlist("ids") if i.isdigit()}
    changes = {}
    for k, v in f.items():
        if k.startswith("set_") and k[4:].isdigit() and v:
            changes[int(k[4:])] = v
    if bulk_value:
        for i in selected:
            changes[i] = bulk_value
    n = skipped = similar = 0
    remember = f.get("remember", "1") == "1"
    with session_scope() as s:
        changed = []
        for tid, value in changes.items():
            t = s.get(Transaction, tid)
            if not t:
                continue
            if _apply_setas(s, t, value):
                n += 1
                changed.append(t)
            elif value != f"{t.txn_type}|{t.category_id or ''}":
                skipped += 1
        s.flush()
        if remember:
            for t in changed:
                similar += learned.learn(s, t)
    msg = (
        f"Saved {n} change(s)."
        + (f" Also applied to {similar} similar transaction(s)." if similar else "")
        + (f" {skipped} skipped (that choice doesn't fit money in/out)." if skipped else "")
    )
    sep = "&" if "?" in nxt else "?"
    return RedirectResponse(f"{nxt}{sep}msg={quote(msg)}", status_code=303)


PAGE_SIZE = 200


def categories(s):
    cats = list(
        s.scalars(
            select(Category)
            .where(Category.is_hidden.is_(False))
            .order_by(Category.kind, Category.sort_order, Category.id)
        )
    )
    return {"income": [c for c in cats if c.kind == "income"], "expense": [c for c in cats if c.kind == "expense"]}


@router.get("")
def txn_list(
    request: Request,
    start: str = "",
    end: str = "",
    account: str = "",
    type: str = "",
    category: str = "",
    q: str = "",
    tag: str = "",
    msg: str = "",
):
    today = date.today()
    try:
        f_start = forms.iso_date(start) if start else date(today.year, today.month, 1)
        f_end = forms.iso_date(end) if end else today
    except forms.FormError:
        f_start, f_end = date(today.year, today.month, 1), today
    with session_scope() as s:
        stmt = select(Transaction).where(Transaction.date >= f_start, Transaction.date <= f_end)
        if account.isdigit():
            stmt = stmt.where(Transaction.account_id == int(account))
        if type in TXN_TYPES:
            stmt = stmt.where(Transaction.txn_type == type)
        if category.isdigit():
            cid = int(category)
            child_ids = [c.id for c in s.scalars(select(Category).where(Category.parent_id == cid))]
            stmt = stmt.where(Transaction.category_id.in_([cid, *child_ids]))
        if q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Transaction.description.ilike(like),
                    Transaction.raw_narration.ilike(like),
                    Transaction.note.ilike(like),
                )
            )
        if tag.strip():
            stmt = stmt.where(Transaction.tags.any(Tag.name == tag.strip()))
        rows = list(s.scalars(stmt.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(PAGE_SIZE + 1)))
        more = len(rows) > PAGE_SIZE
        rows = rows[:PAGE_SIZE]
        # For pairs, show one line (the "out" side) with from → to
        seen, display = set(), []
        for t in rows:
            if t.transfer_group_id:
                if t.transfer_group_id in seen:
                    continue
                seen.add(t.transfer_group_id)
                pair = svc.group(s, t)
                out = next((r for r in pair if r.direction == "out"), t)
                inn = next((r for r in pair if r.direction == "in"), None)
                display.append({"t": out, "from": out.account, "to": inn.account if inn else None})
            else:
                display.append({"t": t, "from": None, "to": None})
        totals = {"in": 0, "out": 0}
        for d in display:
            t = d["t"]
            tt = TXN_TYPES[t.txn_type]
            if tt.counts_income:
                totals["in"] += t.amount_paise
            elif tt.counts_expense:
                totals["out"] += tt.counts_expense * t.amount_paise
        here = str(request.url.path) + ("?" + request.url.query if request.url.query else "")
        here = re.sub(r"[&?]msg=[^&]*", "", here)
        return templates.TemplateResponse(
            request,
            "transactions/list.html",
            {
                "here": here,
                "setas": setas_options(s),
                "active": "/transactions",
                "rows": display,
                "more": more,
                "totals": totals,
                "msg": msg,
                "accounts": acct_svc.list_accounts(s, include_archived=True),
                "cats": categories(s),
                "types": TXN_TYPES,
                "f": {
                    "start": f_start.isoformat(),
                    "end": f_end.isoformat(),
                    "account": account,
                    "type": type,
                    "category": category,
                    "q": q,
                    "tag": tag,
                },
            },
        )


def _form_types(txn):
    if txn and txn.import_id and not txn.transfer_group_id:  # imported row: any type that fits its direction
        ok = (
            {"expense", "fee", *(k for k, _ in OUT_TYPES)}
            if txn.direction == "out"
            else {"income", "refund", *(k for k, _ in IN_TYPES)}
        )
        return {k: t for k, t in TXN_TYPES.items() if k in ok}
    return {k: t for k, t in TXN_TYPES.items() if t.manual or (txn and k == txn.txn_type)}


def _history(s, txn) -> list[dict]:
    from pfos.parakh.record import history

    return history(s, txn.id) if txn and txn.id else []


def _form(request, s, txn=None, inp=None, error=None, nxt="/transactions"):
    accounts = acct_svc.list_accounts(s)
    v = inp or svc.TxnInput(
        txn_type="expense", date=date.today(), amount_paise=0, account_id=accounts[0].id if accounts else 0
    )
    return templates.TemplateResponse(
        request,
        "transactions/form.html",
        {
            "active": "/transactions",
            "txn": txn,
            "v": v,
            "error": error,
            "accounts": accounts,
            "cats": categories(s),
            "types": _form_types(txn),
            "one_sided": bool(txn and txn.import_id and not txn.transfer_group_id),
            "direction": txn.direction if txn else "",
            "pair_types": PAIR_TYPES,
            "methods": PAYMENT_METHODS,
            "type_kinds": {k: t.category_kind for k, t in TXN_TYPES.items()},
            "raw": txn.raw_narration if txn else "",
            "history": _history(s, txn),
            "next": nxt,
        },
        status_code=400 if error else 200,
    )


async def _read(request) -> svc.TxnInput:
    f = await request.form()
    txn_type = f.get("txn_type", "")
    if txn_type not in TXN_TYPES:
        raise forms.FormError("Choose a type.")
    splits = []
    for cid, amt in zip(f.getlist("split_category"), f.getlist("split_amount")):
        if (amt or "").strip() or (cid or "").strip():
            if not cid:
                raise forms.FormError("Choose a category for each split part.")
            splits.append((int(cid), forms.amount(amt, "Split amount")))
    kind = TXN_TYPES[txn_type].category_kind
    return svc.TxnInput(
        txn_type=txn_type,
        date=forms.iso_date(f.get("date", "")),
        amount_paise=forms.amount(f.get("amount", "")),
        account_id=forms.optional_int(f.get("account_id", "")) or 0,
        to_account_id=forms.optional_int(f.get("to_account_id", "")) if txn_type in PAIR_TYPES else None,
        category_id=forms.optional_int(f.get(f"category_{kind}", "")) if kind else None,
        description=f.get("description", ""),
        payment_method=f.get("payment_method", "other"),
        note=f.get("note", ""),
        tags=(f.get("tags", "") or "").split(","),
        splits=splits if (kind == "expense" and f.get("use_splits")) else [],
    )


@router.get("/new")
def new_txn(request: Request):
    with session_scope() as s:
        if not acct_svc.list_accounts(s):
            return RedirectResponse("/accounts?msg=Add+an+account+first.", status_code=303)
        return _form(request, s)


@router.post("/new")
async def create_txn(request: Request):
    inp = None
    try:
        inp = await _read(request)
        with session_scope() as s:
            svc.create(s, inp)
    except (forms.FormError, svc.ValidationError) as e:
        with session_scope() as s:
            return _form(request, s, inp=inp, error=str(e))
    f = await request.form()
    if f.get("again"):
        return RedirectResponse("/transactions/new", status_code=303)
    return RedirectResponse("/transactions?msg=Saved.", status_code=303)


@router.get("/{txn_id}/edit")
def edit_txn(request: Request, txn_id: int, next: str = ""):
    with session_scope() as s:
        t = s.get(Transaction, txn_id)
        if not t:
            return RedirectResponse(safe_next(next), status_code=303)
        return _form(request, s, txn=t, inp=svc.to_input(s, t), nxt=safe_next(next))


def _back(nxt, msg):
    nxt = safe_next(nxt)
    return RedirectResponse(f"{nxt}{'&' if '?' in nxt else '?'}msg={quote(msg)}", status_code=303)


@router.post("/{txn_id}/edit")
async def save_txn(request: Request, txn_id: int):
    inp = None
    form = await request.form()
    nxt = form.get("next", "")
    only_this = form.get("scope") == "line"  # "only this line, or every line from this payee?" (default: the rule)
    try:
        inp = await _read(request)
        with session_scope() as s:
            t = s.get(Transaction, txn_id)
            if not t:
                return _back(nxt, "Not found.")
            if t.import_id and not t.transfer_group_id:
                inp.one_sided_direction, inp.to_account_id, inp.account_id = t.direction, None, t.account_id
            rows = svc.update(s, t, inp)
            similar = 0
            for r in rows:
                if r.import_id:
                    r.review_status, r.tag_source = "reviewed", "owner"
                    learned.fill_counterparty(r)
            s.flush()
            for r in rows:
                if r.import_id and only_this:
                    from pfos.parakh.record import record_answer

                    record_answer(s, r, "L8", "owner", "Your answer (this line only)", 1.0)
                elif r.import_id:
                    similar += learned.learn(s, r)
    except (forms.FormError, svc.ValidationError) as e:
        with session_scope() as s:
            return _form(request, s, txn=s.get(Transaction, txn_id), inp=inp, error=str(e), nxt=safe_next(nxt))
    return _back(nxt, "Saved." + (f" Also applied to {similar} similar transaction(s)." if similar else ""))


@router.post("/{txn_id}/delete")
async def delete_txn(request: Request, txn_id: int):
    nxt = (await request.form()).get("next", "")
    with session_scope() as s:
        t = s.get(Transaction, txn_id)
        if t:
            svc.delete(s, t)
    return _back(nxt, "Deleted.")
