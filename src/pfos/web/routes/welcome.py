"""Onboarding for a new person: tour -> accounts -> statements -> reading -> people -> statement.

Each step saves and moves forward; every page can be revisited until the end, and the statement page
builds the ledger once from what was imported and answered.
"""

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from pfos import settings_store
from pfos.db.ledger_tables import EntryRow
from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.domain.money import to_paise
from pfos.ledger.fx import CURRENCIES
from pfos.legacy import v0
from pfos.people import service as people
from pfos.services import fx as fx_rates
from pfos.services import loans, tour
from pfos.services import onboarding as ob
from pfos.store import ledger as store
from pfos.tagging import ai, engine, local_ai
from pfos.views import ledger_view as lv
from pfos.web.routes.imports import batch_context
from pfos.web.routes.loans import read_new
from pfos.web.templating import templates

router = APIRouter(prefix="/welcome")
PAGES = {
    "tour": "/welcome/tour",
    "accounts": "/welcome/accounts",
    "statements": "/welcome/statements",
    "read": "/welcome/read",
    "people": "/welcome/people",
    "done": "/welcome/done",
}


def _go(url: str, msg: str = "") -> RedirectResponse:
    return RedirectResponse(url + (("&" if "?" in url else "?") + "msg=" + quote(msg) if msg else ""), status_code=303)


def _render(request: Request, name: str, here: str, ctx: dict):
    if not ob.active():  # the tour, opened again later from Settings
        return templates.TemplateResponse(
            request, name, {"steps": [], "here": here, "owner": settings_store.get("owner_name", ""), **ctx}
        )
    reached = ob.step()
    idx = ob.ORDER.index(reached) if reached in ob.ORDER else len(ob.ORDER)
    steps = [
        dict(
            key=k,
            label=label,
            url=PAGES.get(k, ""),
            state="on" if k == here else ("done" if i < idx or i < ob.ORDER.index(here) else ""),
        )
        for i, (k, label) in enumerate(ob.STEPS)
    ]
    return templates.TemplateResponse(
        request, name, {"steps": steps, "here": here, "owner": settings_store.get("owner_name", ""), **ctx}
    )


@router.get("")
def start():
    return RedirectResponse(PAGES.get(ob.step(), "/welcome/accounts"), status_code=303)


# ---------------------------------------------------------------- 2. tour
@router.get("/tour")
def tour_page(request: Request, stop: int = 1):
    n = len(tour.STOPS)
    stop = min(max(stop, 1), n)
    return _render(
        request,
        "welcome/tour.html",
        "tour",
        {"stops": tour.STOPS, "stop": stop, "cur": tour.STOPS[stop - 1], "n": n, "setting_up": ob.active()},
    )


@router.post("/tour")
def tour_done():
    if not ob.active():
        return _go("/")
    ob.reach("accounts")
    return _go("/welcome/accounts")


# ---------------------------------------------------------------- 3. accounts
@router.get("/accounts")
def accounts_page(request: Request, msg: str = ""):
    with session_scope() as s:
        return _render(
            request,
            "welcome/accounts.html",
            "accounts",
            {
                "picker": ob.picker(s),
                "kinds": ob.KINDS,
                "currencies": CURRENCIES,
                "rates": {c: settings_store.get(f"fx:{c}", "") for c in CURRENCIES},
                "msg": msg,
                "n_have": s.scalar(select(func.count()).select_from(Account)) or 0,
            },
        )


@router.post("/accounts")
async def accounts_save(request: Request):
    f = await request.form()
    keys = f.getlist("pick")
    others, problems = [], []
    for i in range(40):
        name = str(f.get(f"o_name_{i}", "")).strip()
        if not name:
            continue
        typed = f.get(f"o_how_{i}") == "typed"
        value, as_of = 0, None
        if typed:
            try:
                value = to_paise(str(f.get(f"o_value_{i}", "0")).replace(",", "").strip() or "0")
                as_of = date.fromisoformat(str(f.get(f"o_date_{i}") or date.today().isoformat()))
            except (ValueError, ArithmeticError):
                problems.append(f"{name}: enter the value as a number, like 250000.")
                continue
        others.append(
            ob.Other(
                name=name,
                kind=str(f.get(f"o_kind_{i}", "bank")),
                currency=str(f.get(f"o_cur_{i}", "INR")),
                typed=typed,
                value_minor=value,
                as_of=as_of,
                institution=str(f.get(f"o_inst_{i}", "")),
            )
        )
    for cur in {o.currency for o in others if o.currency != "INR"}:
        text = str(f.get(f"rate_{cur}", "")).strip()
        try:
            fx_rates.set_rate(cur, text)
        except ValueError:
            problems.append(f"Enter how many rupees one {cur} is worth (for example 61.20).")
    loan = None
    try:
        loan = read_new(f, "l_", "_0")
    except ValueError as e:
        problems.append(f"Loan: {e}")
    if problems:
        return _go("/welcome/accounts", " ".join(problems))
    with session_scope() as s:
        n = ob.create_accounts(s, keys, others)
        if loan and not s.scalar(select(Account.id).where(Account.name == loan["name"][:100])):
            loans.create(s, **loan)
            n += 1
        total = s.scalar(select(func.count()).select_from(Account)) or 0
    if not total:
        return _go("/welcome/accounts", "Pick at least one account.")
    ob.reach("statements")
    return _go("/welcome/statements", f"Added {n} account{'s' if n != 1 else ''}. Now add their statements.")


# ---------------------------------------------------------------- 4. statements
@router.get("/statements")
def statements_page(request: Request, msg: str = "", error: str = ""):
    with session_scope() as s:
        if not s.scalar(select(func.count()).select_from(Account)):
            return _go("/welcome/accounts", "Pick your accounts first.")
        ctx = batch_context(s, "initial")
        return _render(request, "welcome/statements.html", "statements", {"msg": msg, "error": error, **ctx})


def _setas():
    from pfos.web.routes.transactions import setas_options

    with session_scope() as s:
        return setas_options(s)


# ---------------------------------------------------------------- 5. reading
@router.get("/read")
def read_page(request: Request, msg: str = ""):
    with session_scope() as s:
        r = ob.reading(s)
    st = dict(engine.STATUS)
    pending = engine.pending_groups() if st.get("state") != "running" else st.get("groups", 0)
    return _render(
        request,
        "welcome/read.html",
        "read",
        {
            "r": r,
            "ai": st,
            "pending": pending,
            "ai_ok": ai.status().get("ok", False) if st.get("state") != "running" else True,
            "msg": msg,
            "setup": local_ai.state() if st.get("state") != "running" else None,
            "run": st,
            "test": None,
            "back": "/welcome/read",
            "proposals": engine.PROPOSALS,
            "setas": _setas() if engine.PROPOSALS else None,
            "knows": None,
        },
    )


@router.post("/read/ai")
def read_ai():
    started = engine.start_background()
    return _go("/welcome/read", "The local AI is reading the rest." if started else "The local AI is already running.")


@router.post("/read")
def read_next():
    ob.reach("people")
    return _go("/welcome/people")


# ---------------------------------------------------------------- 6. people
@router.get("/people")
def people_page(request: Request, msg: str = ""):
    with session_scope() as s:
        people.sync(s)
        cands = ob.people_candidates(s)
        qs = [q for q in people.questions(s) if q.kind == "same?"]
        return _render(
            request,
            "welcome/people.html",
            "people",
            {"cands": cands, "relations": ob.RELATIONS, "questions": qs, "msg": msg},
        )


@router.post("/people")
async def people_save(request: Request):
    f = await request.form()
    changed = answered = 0
    with session_scope() as s:
        for k, v in f.items():
            if k.startswith("rel_") and v:
                key = k[4:]
                changed += ob.set_relation(s, key, str(v), str(f.get(f"name_{key}", "")))
                answered += 1
        people.sync(s)
    if f.get("then") == "next":
        ob.reach("done")
        return _go("/welcome/done")
    return _go("/welcome/people", f"Saved {answered} answer(s); {changed} row(s) updated by the new rules.")


# ---------------------------------------------------------------- 7. statement
@router.get("/done")
def done_page(request: Request):
    with session_scope() as s:
        built = False
        if not s.scalar(select(func.count()).select_from(EntryRow)) and s.scalar(
            select(func.count()).select_from(Transaction)
        ):
            v0.convert(s)
            built = True
    with session_scope() as s:
        st = _statement(s)
        st["built"] = built
    return _render(request, "welcome/done.html", "done", {"st": st})


@router.post("/finish")
def finish():
    ob.finish()
    return _go("/", "You're set up. New statements go in through Import statements; questions wait in the Inbox.")


def _statement(s) -> dict:
    dates = [d for (d,) in s.execute(select(EntryRow.date).where(EntryRow.description.not_like("Opening balance%")))]
    if not dates:
        return {"empty": True}
    first, last = min(dates), max(dates)
    months = []
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        start = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1)
        mo = lv.month(s, start, date.fromordinal(end.toordinal() - 1))
        months.append(
            dict(
                label=start.strftime("%b %Y"),
                income=mo.income_paise,
                spent=mo.spent_paise,
                invested=mo.invested_paise,
                kept=mo.kept_paise,
            )
        )
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    whole = lv.month(s, first, last)
    accts = lv.my_accounts(s)
    owed, owe = lv.people_totals(s)
    opening = -store.account_balances(s).get("Equity:Opening", 0)  # what the accounts started with
    checks = v0.parity(s)
    total_rows, converted = v0.legacy_rows_converted(s)
    from pfos.web.routes.inbox import queue

    items = queue(s)
    return {
        "empty": False,
        "first": first,
        "last": last,
        "months": months,
        "income": whole.income_paise,
        "spent": whole.spent_paise,
        "invested": whole.invested_paise,
        "kept": whole.kept_paise,
        "spend": lv.fold(whole.spend),
        "accounts": accts,
        "closing": lv.total_paise(accts) + owed - owe,
        "opening": opening,
        "owed": owed,
        "owe": owe,
        "checks_ok": sum(1 for c in checks if c.ok),
        "checks": len(checks),
        "rows": total_rows,
        "rows_ok": converted,
        "unbalanced": len(store.unbalanced_entries(s)),
        "questions": len(items),
    }
