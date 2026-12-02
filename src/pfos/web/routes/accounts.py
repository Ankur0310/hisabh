"""Accounts: list, create, edit, archive, quick setup, detail with running balance."""

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Account, ImportFile, Transaction
from pfos.db.session import session_scope
from pfos.domain.money import format_inr, to_paise
from pfos.domain.types import ACCOUNT_KINDS, ASSET_CLASSES, LIABILITY_KINDS, signed_effect
from pfos.importers import registry
from pfos.ledger.fx import CURRENCIES
from pfos.services import accounts as svc
from pfos.web import forms
from pfos.web.templating import templates

READERS = [
    "generic_bank",
    "generic_card",
    *sorted(set(registry.LABELS) - {"generic_bank", "generic_card", "manual"}),
    "manual",
]

router = APIRouter(prefix="/accounts")


def history_start() -> date:
    return date.fromisoformat(settings_store.get("history_start", "2026-06-01"))


@router.get("")
def account_list(request: Request, msg: str = ""):
    with session_scope() as s:
        accts = svc.list_accounts(s, include_archived=True)
        bal = svc.balances(s, accts)
        groups = []
        for kind, label in ACCOUNT_KINDS.items():
            items = [a for a in accts if a.kind == kind and not a.is_archived]
            if items:
                groups.append((label, kind in LIABILITY_KINDS, items, sum(bal[a.id] for a in items)))
        archived = [a for a in accts if a.is_archived]
        return templates.TemplateResponse(
            request,
            "accounts/list.html",
            {
                "active": "/accounts",
                "groups": groups,
                "archived": archived,
                "bal": bal,
                "msg": msg,
                "has_accounts": bool(accts),
                "history_start": history_start(),
            },
        )


@router.post("/quick-setup")
async def quick_setup(request: Request):
    form = await request.form()
    try:
        start = forms.iso_date(form.get("opening_date", ""), "Start date")
    except forms.FormError as e:
        return RedirectResponse(f"/accounts?msg={e}", status_code=303)
    settings_store.set("history_start", start.isoformat())
    with session_scope() as s:
        n = svc.create_owner_accounts(s, start)
    return RedirectResponse(f"/accounts?msg=Created+{n}+accounts.+Now+add+each+opening+balance.", status_code=303)


def _back_to(nxt: str) -> str:
    """Where to go after adding an account: back to the import that sent you, else the accounts list."""
    return nxt if nxt.startswith("/import/") and "//" not in nxt else ""


def _form_ctx(request, account, error=None, values=None, nxt=""):
    with session_scope() as s:
        fds = [a for a in svc.list_accounts(s) if a.kind == "fd" and (not account or a.id != account.id)]
    return templates.TemplateResponse(
        request,
        "accounts/form.html",
        {
            "active": "/accounts",
            "account": account,
            "error": error,
            "v": values or {},
            "kinds": ACCOUNT_KINDS,
            "asset_classes": ASSET_CLASSES,
            "fds": fds,
            "today": history_start().isoformat(),
            "currencies": list(CURRENCIES),
            "readers": [(k, registry.LABELS[k]) for k in READERS],
            "next": _back_to(nxt),
        },
        status_code=400 if error else 200,
    )


def _values_from_account(a: Account) -> dict:
    return dict(
        name=a.name,
        kind=a.kind,
        institution=a.institution,
        last4=a.last4,
        opening_balance=f"{a.opening_balance_paise / 100:.2f}",
        opening_date=a.opening_date.isoformat(),
        credit_limit="" if a.credit_limit_paise is None else f"{a.credit_limit_paise / 100:.2f}",
        statement_day=a.statement_day or "",
        due_day=a.due_day or "",
        linked_account_id=a.linked_account_id or "",
        asset_class=a.asset_class,
        currency=a.currency or "INR",
        source_parser=a.source_parser or registry.default_source(a.kind),
    )


def _apply(s, a: Account, f) -> None:
    name = (f.get("name") or "").strip()
    if not name:
        raise forms.FormError("Enter an account name.")
    clash = s.scalar(select(Account).where(Account.name == name))
    if clash and clash.id != a.id:
        raise forms.FormError("An account with this name already exists.")
    kind = f.get("kind")
    if kind not in ACCOUNT_KINDS:
        raise forms.FormError("Choose an account type.")
    last4 = (f.get("last4") or "").strip()
    if last4 and not (last4.isdigit() and len(last4) == 4):
        raise forms.FormError("Last 4 digits must be exactly 4 numbers (never the full number).")
    a.name, a.kind, a.institution, a.last4 = name, kind, (f.get("institution") or "").strip(), last4
    a.opening_balance_paise = forms.amount(
        f.get("opening_balance", "0"), "Opening balance", allow_zero=True, allow_negative=True
    )
    a.opening_date = forms.iso_date(f.get("opening_date", ""), "Opening date")
    is_card = kind == "credit_card"
    a.credit_limit_paise = forms.optional_amount(f.get("credit_limit", ""), "Credit limit") if is_card else None
    a.statement_day = forms.day_of_month(f.get("statement_day", ""), "Statement day") if is_card else None
    a.due_day = forms.day_of_month(f.get("due_day", ""), "Due day") if is_card else None
    a.linked_account_id = forms.optional_int(f.get("linked_account_id", "")) if is_card else None
    a.asset_class = f.get("asset_class", "") if kind in ("investment", "crypto") else ""
    cur = f.get("currency") or "INR"
    a.currency = cur if cur in CURRENCIES else "INR"
    src = f.get("source_parser") or ""
    a.source_parser = src if src in registry.LABELS else registry.default_source(kind)


@router.get("/new")
def new_account(request: Request, next: str = ""):
    return _form_ctx(request, None, nxt=next)


@router.post("/new")
async def create_account(request: Request):
    f = await request.form()
    try:
        with session_scope() as s:
            a = Account(opening_date=history_start())
            _apply(s, a, f)
            s.add(a)
            name = a.name
    except forms.FormError as e:
        return _form_ctx(request, None, str(e), dict(f), nxt=str(f.get("next", "")))
    back = _back_to(str(f.get("next", "")))
    if back:  # added from an import: back to it, with the new account's upload box ready
        return RedirectResponse(f"{back}?msg={quote(f'{name} added. Add its statements below.')}", status_code=303)
    return RedirectResponse("/accounts?msg=Account+added.", status_code=303)


@router.get("/{account_id}/edit")
def edit_account(request: Request, account_id: int):
    with session_scope() as s:
        a = s.get(Account, account_id)
        if not a:
            return RedirectResponse("/accounts", status_code=303)
        return _form_ctx(request, a, values=_values_from_account(a))


@router.post("/{account_id}/edit")
async def save_account(request: Request, account_id: int):
    f = await request.form()
    try:
        with session_scope() as s:
            a = s.get(Account, account_id)
            if not a:
                return RedirectResponse("/accounts", status_code=303)
            _apply(s, a, f)
    except forms.FormError as e:
        with session_scope() as s:
            a = s.get(Account, account_id)
            return _form_ctx(request, a, str(e), dict(f))
    return RedirectResponse(f"/accounts/{account_id}", status_code=303)


@router.post("/{account_id}/archive")
def toggle_archive(account_id: int):
    with session_scope() as s:
        a = s.get(Account, account_id)
        if a:
            a.is_archived = not a.is_archived
    return RedirectResponse("/accounts", status_code=303)


@router.post("/{account_id}/reconcile")
async def reconcile(request: Request, account_id: int):
    """D66: 'Match platform value' for investment / crypto accounts — one adjustment for the difference on that
    date, so the account equals what INDmoney / CoinDCX show as invested. History stays; repeat any time."""
    f = await request.form()
    try:
        target = to_paise(str(f.get("amount", "")).replace(",", "").replace("₹", "").strip())
        on = date.fromisoformat(str(f.get("on") or date.today().isoformat()))
    except (ValueError, TypeError, ArithmeticError):
        return RedirectResponse(f"/accounts/{account_id}?msg=Enter+a+valid+amount+and+date", status_code=303)
    with session_scope() as s:
        a = s.get(Account, account_id)
        if not a or (a.kind not in ("investment", "crypto") and a.source_parser != "manual"):
            return RedirectResponse("/accounts", status_code=303)
        invest = a.kind in ("investment", "crypto", "fd")
        txns = list(s.scalars(select(Transaction).where(Transaction.account_id == a.id, Transaction.date <= on)))
        bal = a.opening_balance_paise + sum(signed_effect(a.kind, t.direction, t.amount_paise) for t in txns)
        diff = target - bal
        if diff:
            s.add(
                Transaction(
                    account_id=a.id,
                    date=on,
                    amount_paise=abs(diff),
                    direction="in" if diff > 0 else "out",
                    txn_type=("investment" if diff > 0 else "investment_withdrawal") if invest else "unclassified",
                    raw_narration=f"Value set to {target / 100:,.2f} {a.currency or 'INR'} on {on:%d %b %Y}"
                    if a.source_parser == "manual"
                    else f"Matched to platform invested value {format_inr(target)} on {on:%d %b %Y}",
                    description="",
                    tag_source="reconcile",
                    review_status="reviewed",
                    note="Adjustment: profit already booked on sales, shares not in your reports, charges",
                )
            )
        msg = (
            (
                f"Updated: a change of {diff / 100:,.2f} {a.currency or 'INR'} added."
                if a.source_parser == "manual"
                else f"Matched: adjustment of {format_inr(diff)} added."
            )
            if diff
            else "Already matches."
        )
    return RedirectResponse(f"/accounts/{account_id}?msg={quote(msg)}", status_code=303)


@router.get("/{account_id}")
def account_detail(request: Request, account_id: int):
    with session_scope() as s:
        a = s.get(Account, account_id)
        if not a:
            return RedirectResponse("/accounts", status_code=303)
        txns = list(
            s.scalars(
                select(Transaction).where(Transaction.account_id == a.id).order_by(Transaction.date, Transaction.id)
            )
        )
        running, bal = [], a.opening_balance_paise
        for t in txns:
            bal += signed_effect(a.kind, t.direction, t.amount_paise)
            running.append((t, bal))
        running.reverse()
        last = s.scalar(
            select(ImportFile.period_to)
            .where(ImportFile.account_id == a.id, ImportFile.status == "committed", ImportFile.period_to.is_not(None))
            .order_by(ImportFile.period_to.desc())
        )
        mirrored = any(t.tag_source == "card_mirror" for t in txns)
        return templates.TemplateResponse(
            request,
            "accounts/detail.html",
            {
                "as_of": last,
                "mirrored": mirrored,
                "msg": request.query_params.get("msg", ""),
                "today": date.today().isoformat(),
                "active": "/accounts",
                "a": a,
                "rows": running,
                "balance": bal,
                "is_liability": a.kind in LIABILITY_KINDS,
                "kind_label": ACCOUNT_KINDS[a.kind],
                "asset_label": ASSET_CLASSES.get(a.asset_class, ""),
                "available": (a.credit_limit_paise - bal) if a.credit_limit_paise is not None else None,
            },
        )
