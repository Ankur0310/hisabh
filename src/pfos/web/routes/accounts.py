"""Accounts: list, create, edit, archive, quick setup, detail with running balance."""

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.domain.money import format_inr, to_paise
from pfos.domain.types import ACCOUNT_KINDS, signed_effect
from pfos.importers import registry
from pfos.ledger.fx import CURRENCIES
from pfos.web import forms

router = APIRouter(prefix="/accounts")


def history_start() -> date:
    return date.fromisoformat(settings_store.get("history_start", "2026-06-01"))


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
