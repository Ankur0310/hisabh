"""Transactions: list with filters, manual add, edit, delete."""

from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from pfos.db.models import Category, Transaction
from pfos.domain.types import PAIR_TYPES, TXN_TYPES
from pfos.services import transactions as svc
from pfos.web import forms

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


def categories(s):
    cats = list(
        s.scalars(
            select(Category)
            .where(Category.is_hidden.is_(False))
            .order_by(Category.kind, Category.sort_order, Category.id)
        )
    )
    return {"income": [c for c in cats if c.kind == "income"], "expense": [c for c in cats if c.kind == "expense"]}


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


def _back(nxt, msg):
    nxt = safe_next(nxt)
    return RedirectResponse(f"{nxt}{'&' if '?' in nxt else '?'}msg={quote(msg)}", status_code=303)
