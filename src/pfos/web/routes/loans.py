"""Loans the owner is repaying: add one, change its details, a new rate, or the lender's figure."""

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from pfos.db.models import Account
from pfos.db.session import session_scope
from pfos.domain.money import to_paise
from pfos.services import loans
from pfos.web.templating import templates

router = APIRouter()


def _money(text: str, what: str) -> int:
    try:
        return to_paise(text.replace(",", "").replace("₹", "").strip() or "0")
    except (ValueError, ArithmeticError) as e:
        raise ValueError(f"Enter the {what} as a number, like 25000.") from e


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text) if text else date.today()
    except ValueError as e:
        raise ValueError("Pick a date.") from e


def read_new(f, p: str = "", sfx: str = "") -> dict | None:
    """The fields of a new loan (from the Money form or a setup row). None when the row is empty."""
    g = lambda k: str(f.get(f"{p}{k}{sfx}", "") or "").strip()  # noqa: E731
    if not g("name"):
        return None
    return dict(
        name=g("name"),
        lender=g("lender"),
        digits=g("digits"),
        owed_paise=_money(g("owed"), "amount owed"),
        as_of=_day(g("date")),
        rate_bp=loans.parse_rate(g("rate")),
        emi_paise=_money(g("emi"), "EMI"),
    )


def _back(account_id: int, msg: str) -> RedirectResponse:
    with session_scope() as s:
        a = s.get(Account, account_id)
        code = loans.code_of(a) if a else ""
    return RedirectResponse(f"/money?acct={quote(code)}&msg={quote(msg)}", status_code=303)


@router.get("/loans/new")
def new_page(request: Request, error: str = ""):
    return templates.TemplateResponse(request, "loans/new.html", {"active": "/money", "error": error})


@router.post("/loans/new")
async def new_save(request: Request):
    f = await request.form()
    try:
        fields = read_new(f)
    except ValueError as e:
        return RedirectResponse("/loans/new?error=" + quote(str(e)), status_code=303)
    if fields is None:
        return RedirectResponse("/loans/new?error=" + quote("Give the loan a name."), status_code=303)
    with session_scope() as s:
        if s.scalar(select(Account.id).where(Account.name == fields["name"][:100])):
            return RedirectResponse("/loans/new?error=" + quote("You already have an account with that name."), 303)
        a = loans.create(s, **fields)
        aid = a.id
    return _back(aid, f"Added {fields['name']}. EMIs in your statements are split into interest and principal.")


@router.post("/loans/{account_id}/terms")
async def terms_save(request: Request, account_id: int):
    f = await request.form()
    try:
        rate = loans.parse_rate(str(f.get("rate", "")))
        emi = _money(str(f.get("emi", "")), "EMI")
    except ValueError as e:
        return _back(account_id, str(e))
    with session_scope() as s:
        if s.get(Account, account_id) is None:
            return RedirectResponse("/money", status_code=303)
        row = loans.terms(s, account_id)
        row.ref_digits = loans.digits_only(str(f.get("digits", "")))[-20:]
        row.rate_bp, row.emi_paise = rate, emi
    return _back(account_id, "Saved. Payments are worked out again with these details.")


@router.post("/loans/{account_id}/event")
async def event_add(request: Request, account_id: int):
    f = await request.form()
    kind = str(f.get("kind", ""))
    try:
        on = _day(str(f.get("on", "")))
        value = (
            loans.parse_rate(str(f.get("value", ""))) if kind == "rate" else _money(str(f.get("value", "")), "amount")
        )
        with session_scope() as s:
            if s.get(Account, account_id) is None:
                return RedirectResponse("/money", status_code=303)
            loans.add_event(s, account_id, on, kind, value)
    except ValueError as e:
        return _back(account_id, str(e))
    return _back(
        account_id, "New rate saved." if kind == "rate" else "Lender's figure saved; the difference is corrected."
    )


@router.post("/loans/{account_id}/event/{event_id}/remove")
def event_remove(account_id: int, event_id: int):
    with session_scope() as s:
        loans.remove_event(s, account_id, event_id)
    return _back(account_id, "Removed.")
