"""Money: your accounts on the left, the selected account's lines on the right (from the ledger)."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from pfos.db.ledger_tables import LedgerAccountRow
from pfos.db.session import session_scope
from pfos.services import loans
from pfos.services import recurring as rec_svc
from pfos.store import ledger as store
from pfos.views import ledger_view as lv
from pfos.web.templating import templates

router = APIRouter()

FILTERS = [
    ("All", ""),
    ("Money in", "in"),
    ("Money out", "out"),
    ("Moves between my accounts", "move"),
    ("Needs your answer", "ask"),
]


@router.get("/money")
def money_page(request: Request, acct: str = "", f: str = "", msg: str = ""):
    with session_scope() as s:
        if not lv.has_ledger(s):
            return RedirectResponse("/accounts", status_code=303)
        accts = lv.my_accounts(s)
        cur = next((a for a in accts if a.code == acct), accts[0] if accts else None)
        lines = lv.account_lines(s, cur.code) if cur else []
        shown = [x for x in lines if not f or x.kind == f]
        groups: list[tuple[str, list[lv.AccountLine]]] = []
        for a in accts:
            if not groups or groups[-1][0] != a.group:
                groups.append((a.group, []))
            groups[-1][1].append(a)
        owed, owe = lv.people_totals(s)
        loan = None
        if cur and cur.code.startswith(loans.LOAN_PREFIX):
            row: LedgerAccountRow | None = store.get_account(s, cur.code)
            if row is not None and row.legacy_account_id is not None:
                loan = loans.summary(s, row.legacy_account_id)
        points = [(x.date.isoformat(), x.balance_paise) for x in reversed(lines)]
        coming = rec_svc.upcoming(s)
        return templates.TemplateResponse(
            request,
            "money.html",
            {
                "active": "/money",
                "groups": groups,
                "cur": cur,
                "lines": shown,
                "n_all": len(lines),
                "filters": FILTERS,
                "f": f,
                "total": lv.total_paise(accts),
                "owed": owed,
                "owe": owe,
                "loan": loan,
                "points": points,
                "coming": coming,
                "msg": msg,
            },
        )
