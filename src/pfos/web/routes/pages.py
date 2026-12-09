"""Overview, settings and placeholder pages."""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from pfos import security, settings_store
from pfos.db.models import ImportBatch, SavedPassword, Transaction
from pfos.db.session import session_scope
from pfos.ledger import fx
from pfos.people import service as people
from pfos.services import fx as fx_rates
from pfos.services import vault
from pfos.views import ledger_view as lv

router = APIRouter()


def _from_first(months):
    """Drop the months before the first one with any money in or out (before the statements start)."""
    while months and not (months[0][1].income_paise or months[0][1].spent_paise or months[0][1].invested_paise):
        months = months[1:]
    return months


def _ledger_today(s, start, end):
    accts = lv.my_accounts(s)
    m = lv.month(s, start, end)
    owed, owe = lv.people_totals(s)
    vs = [v for v in people.views(s) if v.owes_me > 0 or v.i_owe > 0]
    vs.sort(key=lambda v: -max(v.owes_me, v.i_owe))
    return dict(
        accounts=[
            dict(
                name=a.name,
                group=a.group,
                balance=a.balance_paise,
                is_liability=a.is_liability,
                as_of=a.as_of,
                currency=a.currency,
                own=a.own_minor,
                href="/money?acct=" + quote(a.code),
            )
            for a in accts
        ],
        total=lv.total_paise(accts),
        income=m.income_paise,
        spend=lv.fold(m.spend),
        invested=m.invested_paise,
        repaid=m.repaid_paise,
        trend=[
            dict(
                label=day.strftime("%b %Y"),
                short=day.strftime("%b"),
                income=x.income_paise,
                spent=x.spent_paise,
                invested=x.invested_paise,
                repaid=x.repaid_paise,
            )
            for day, x in _from_first(lv.trend(s, start))
        ],
        owed=owed,
        owe=owe,
        people=[
            dict(name=v.person.name, key=v.person.key, owes_me=v.owes_me > 0, amount=max(v.owes_me, v.i_owe))
            for v in vs[:5]
        ],
    )


@router.post("/settings/profile")
def save_profile(name: str = Form(...), full_name: str = Form("")):
    if name.strip():
        settings_store.set("owner_name", name.strip())
    settings_store.set("owner_full_name", " ".join(full_name.split()))
    return RedirectResponse("/settings?msg=Profile+saved.", status_code=303)


@router.post("/settings/passwords/clear")
def clear_passwords():
    with session_scope() as s:
        for r in s.scalars(select(SavedPassword)):
            s.delete(r)
    return RedirectResponse("/settings?msg=Saved+statement+passwords+deleted.", status_code=303)


@router.post("/settings/start-fresh")
def start_fresh(confirm: str = Form("")):
    if confirm.strip().upper() != "DELETE":
        return RedirectResponse("/settings?error=Type+DELETE+to+confirm.", status_code=303)
    with session_scope() as s:
        for t in s.scalars(select(Transaction)):
            s.delete(t)
        for b in s.scalars(select(ImportBatch)):
            s.delete(b)
    return RedirectResponse(
        "/settings?msg=All+transactions+and+imports+deleted.+Accounts+and+settings+kept.", status_code=303
    )


@router.post("/settings/pin")
def change_pin(request: Request, current: str = Form(...), pin: str = Form(...), confirm: str = Form(...)):
    if not security.verify_pin(current, settings_store.get("pin_hash", "")):
        return RedirectResponse("/settings?error=Current+PIN+is+wrong.", status_code=303)
    error = security.validate_new_pin(pin, confirm)
    if error:
        return RedirectResponse(f"/settings?error={error.replace(' ', '+')}", status_code=303)
    with session_scope() as s:
        from pfos.mail import auto as mail_auto

        vault.rekey(current, pin, [*s.scalars(select(SavedPassword)), *mail_auto.secret_rows(s)])
    settings_store.set("pin_hash", security.hash_pin(pin))
    from pfos.services import biometric

    biometric.rekey(pin)  # fingerprints held the old PIN: turn them on again with the new one
    return RedirectResponse("/settings?msg=PIN+changed.", status_code=303)


@router.post("/settings/rates")
async def save_rates(request: Request):
    f = await request.form()
    bad = []
    for c in fx.CURRENCIES:
        text = str(f.get(f"rate_{c}", "")).strip()
        if c == "INR" or not text:
            continue
        try:
            fx_rates.set_rate(c, text)
        except ValueError:
            bad.append(c)
    msg = f"Check the rate for {', '.join(bad)}." if bad else "Exchange rates saved. They apply to totals from now on."
    return RedirectResponse("/settings?" + ("error=" if bad else "msg=") + msg.replace(" ", "+"), status_code=303)
