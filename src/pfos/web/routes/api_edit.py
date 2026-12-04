"""Editing from the new screens: one transaction (load its form, save, delete), a cash payment, an account and a
loan. Each builds the same form the old pages posted and calls the same code, but answers in JSON, so a mistake
comes back as a message instead of a page."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from starlette.datastructures import FormData, UploadFile

from pfos.db.models import Transaction
from pfos.db.session import session_scope
from pfos.domain.types import ACCOUNT_KINDS, ASSET_CLASSES, PAIR_TYPES, PAYMENT_METHODS
from pfos.services import accounts as acct_svc
from pfos.services import transactions as svc
from pfos.tagging import learned
from pfos.web import forms

router = APIRouter(prefix="/api/v1")


class _Req:
    """Just enough of a request for the form readers: .form() returns the fields."""

    def __init__(self, fields: list[tuple[str, str | UploadFile]]):
        self._f = FormData(fields)

    async def form(self) -> FormData:
        return self._f


def _fields(body: dict[str, Any]) -> list[tuple[str, str | UploadFile]]:
    out: list[tuple[str, str | UploadFile]] = []
    for k, v in body.items():
        if isinstance(v, list):
            out += [(k, str(x)) for x in v]
        elif v is not None and v is not False:
            out.append((k, "1" if v is True else str(v)))
    return out


def _cats(s) -> dict[str, list[dict]]:
    from pfos.web.routes.transactions import categories

    c = categories(s)
    return {k: [{"id": x.id, "name": x.full_name} for x in v] for k, v in c.items()}


@router.get("/txn/{txn_id}")
def txn_form(txn_id: int) -> dict:
    """What the editor needs: the values, the types that fit, accounts, categories. txn_id 0: a new cash payment."""
    from pfos.web.routes.transactions import _form_types, _history

    with session_scope() as s:
        t = s.get(Transaction, txn_id) if txn_id else None
        if txn_id and t is None:
            raise HTTPException(404, "That transaction is gone.")
        accounts = acct_svc.list_accounts(s)
        v = (
            svc.to_input(s, t)
            if t
            else svc.TxnInput(
                txn_type="expense", date=date.today(), amount_paise=0, account_id=accounts[0].id if accounts else 0
            )
        )
        types = _form_types(t)
        return {
            "id": txn_id,
            "values": {
                "txn_type": v.txn_type,
                "date": v.date.isoformat(),
                "amount": v.amount_paise / 100 if v.amount_paise else "",
                "account_id": v.account_id,
                "to_account_id": v.to_account_id,
                "category_id": v.category_id,
                "description": v.description,
                "payment_method": v.payment_method,
                "note": v.note,
                "tags": ", ".join(x for x in v.tags if x),
                "splits": [{"category_id": c, "amount": a / 100} for c, a in v.splits],
            },
            "types": [
                {"key": k, "label": x.label, "category": x.category_kind, "pair": k in PAIR_TYPES}
                for k, x in types.items()
            ],
            "oneSided": bool(t and t.import_id and not t.transfer_group_id),
            "direction": t.direction if t else "",
            "imported": bool(t and t.import_id),
            "raw": t.raw_narration if t else "",
            "payee": (t.counterparty_name if t else "") or "",
            "accounts": [{"id": a.id, "name": a.name, "kind": a.kind} for a in accounts],
            "categories": _cats(s),
            "methods": [{"key": k, "label": lbl} for k, lbl in PAYMENT_METHODS.items()],
            "history": [
                {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in h.items()}
                if isinstance(h, dict)
                else str(h)
                for h in _history(s, t)
            ],
        }


@router.post("/txn/{txn_id}")
async def txn_save(txn_id: int, body: dict) -> dict:
    """Save the editor. scope = line: this line only; otherwise every line from this payee learns the answer."""
    from pfos.web.routes.transactions import _read

    only_this = body.get("scope") == "line"
    try:
        inp = await _read(_Req(_fields(body)))
        with session_scope() as s:
            if not txn_id:
                svc.create(s, inp)
                return {"ok": True, "message": "Saved."}
            t = s.get(Transaction, txn_id)
            if not t:
                raise HTTPException(404, "That transaction is gone.")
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
        raise HTTPException(400, str(e)) from e
    return {
        "ok": True,
        "message": "Saved." + (f" Also applied to {similar} similar transaction(s)." if similar else ""),
    }


@router.delete("/txn/{txn_id}")
def txn_delete(txn_id: int) -> dict:
    with session_scope() as s:
        t = s.get(Transaction, txn_id)
        if t:
            svc.delete(s, t)
    return {"ok": True, "message": "Deleted."}


@router.get("/txn-of-entry/{entry_id}")
def txn_of_entry(entry_id: int) -> dict:
    """The statement row behind a ledger line (Money), to open it in the editor."""
    from pfos.db.ledger_tables import PostingRow, StatementLineRow

    with session_scope() as s:
        tid = s.scalar(
            select(StatementLineRow.legacy_transaction_id)
            .join(PostingRow, PostingRow.statement_line_id == StatementLineRow.id)
            .where(PostingRow.entry_id == entry_id, StatementLineRow.legacy_transaction_id.is_not(None))
            .limit(1)
        )
        return {"txnId": tid}


@router.get("/account-form")
def account_form() -> dict:
    return {
        "kinds": [{"key": k, "label": v} for k, v in ACCOUNT_KINDS.items() if k != "loan"],
        "assetClasses": [{"key": k, "label": v} for k, v in ASSET_CLASSES.items()],
    }


@router.post("/accounts")
def account_add(body: dict) -> dict:
    """A new account, checked by the same code the Accounts page used."""
    from pfos.db.models import Account
    from pfos.web.routes.accounts import _apply, history_start

    f = FormData(_fields(body))
    try:
        with session_scope() as s:
            a = Account(opening_date=history_start())
            _apply(s, a, f)
            s.add(a)
            name = a.name
    except forms.FormError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "message": f"Added {name}."}


@router.post("/loans")
def loan_add(body: dict) -> dict:
    """A loan you are repaying: EMIs in statements are then split into interest and principal."""
    from pfos.db.models import Account
    from pfos.services import loans
    from pfos.web.routes.loans import read_new

    try:
        fields = read_new(FormData(_fields(body)))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if fields is None:
        raise HTTPException(400, "Give the loan a name.")
    with session_scope() as s:
        if s.scalar(select(Account.id).where(Account.name == fields["name"][:100])):
            raise HTTPException(400, "You already have an account with that name.")
        a = loans.create(s, **fields)
        code = loans.code_of(a)
    return {
        "ok": True,
        "code": code,
        "message": f"Added {fields['name']}. EMIs in your statements are split into interest and principal.",
    }


@router.get("/accounts/manage")
def accounts_manage() -> dict:
    """Every account (archived too) with its saved details, for editing."""
    from pfos.db.models import Account
    from pfos.web.routes.accounts import _values_from_account

    with session_scope() as s:
        rows = list(s.scalars(select(Account).order_by(Account.is_archived, Account.name)))
        bal = acct_svc.balances(s)
        return {
            "accounts": [
                {
                    "id": a.id,
                    "name": a.name,
                    "kind": a.kind,
                    "archived": a.is_archived,
                    "balance": bal.get(a.id, 0),
                    "currency": a.currency or "INR",
                    "manual": a.source_parser == "manual",
                    "values": {k: str(v) if v is not None else "" for k, v in _values_from_account(a).items()},
                }
                for a in rows
            ],
            "kinds": [{"key": k, "label": v} for k, v in ACCOUNT_KINDS.items() if k != "loan"],
            "assetClasses": [{"key": k, "label": v} for k, v in ASSET_CLASSES.items()],
        }


@router.post("/accounts/{account_id}")
def account_edit(account_id: int, body: dict) -> dict:
    from pfos.db.models import Account
    from pfos.web.routes.accounts import _apply

    try:
        with session_scope() as s:
            a = s.get(Account, account_id)
            if a is None:
                raise HTTPException(404, "That account is gone.")
            _apply(s, a, FormData(_fields(body)))
            name = a.name
    except forms.FormError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "message": f"Saved {name}."}


@router.get("/loans/{code:path}")
def loan_json(code: str) -> dict:
    """A loan's figures and its details, for the Money screen."""
    from pfos.db.ledger_tables import LedgerAccountRow
    from pfos.services import loans
    from pfos.store import ledger as store

    with session_scope() as s:
        row: LedgerAccountRow | None = store.get_account(s, code)
        if row is None or row.legacy_account_id is None:
            raise HTTPException(404, "No such loan")
        sm = loans.summary(s, row.legacy_account_id)
        if sm is None:
            raise HTTPException(404, "No such loan")
        p = sm.projection
        return {
            "accountId": sm.account_id,
            "name": sm.name,
            "lender": sm.lender,
            "digits": sm.digits,
            "rate": sm.rate_text if sm.rate_bp else "",
            "emi": sm.emi_paise,
            "start": sm.start.isoformat(),
            "owedAtStart": sm.owed_at_start,
            "owedNow": sm.owed_now,
            "interestDue": sm.interest_due,
            "principalPaid": sm.principal_paid,
            "interestPaid": sm.interest_paid,
            "payments": sm.payments,
            "lastPayment": sm.last_payment.isoformat() if sm.last_payment else None,
            "matchesPayments": sm.matches_payments,
            "emisLeft": getattr(p, "emis_left", None) if p else None,
            "lastEmi": p.last_emi.isoformat() if p and getattr(p, "last_emi", None) else None,
            "interestByFy": [[fy, v] for fy, v in sm.interest_by_fy],
            "events": [{"id": e.id, "on": e.on_date.isoformat(), "kind": e.kind, "value": e.value} for e in sm.events],
        }


@router.get("/transfers")
def transfers_json() -> dict:
    """Pairs to confirm, and the ones already linked."""
    from pfos.services import transfers as tr_svc

    def side(t: Transaction) -> dict:
        return {
            "id": t.id,
            "date": t.date.isoformat(),
            "account": t.account.name if t.account else "",
            "text": t.raw_narration or t.description,
            "amount": t.amount_paise,
        }

    with session_scope() as s:
        sure, maybe = tr_svc.find_pairs(s)
        linked: dict[str, list[Transaction]] = {}
        for t in s.scalars(
            select(Transaction).where(Transaction.transfer_group_id.is_not(None)).order_by(Transaction.date.desc())
        ):
            linked.setdefault(str(t.transfer_group_id), []).append(t)
        pairs = []
        for gid, ts in list(linked.items())[:300]:
            o = next((t for t in ts if t.direction == "out"), ts[0])
            i = next((t for t in ts if t.direction == "in"), None)
            pairs.append(
                {
                    "gid": gid,
                    "out": side(o),
                    "in": side(i) if i else None,
                    "type": o.txn_type.replace("_", " "),
                    "imported": all(t.import_id for t in ts),
                }
            )
        return {
            "sure": len(sure),
            "maybe": [{"out": side(o), "in": side(i)} for o, i in maybe],
            "pairs": pairs,
        }
