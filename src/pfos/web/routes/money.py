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


PER_PAGE = 50  # account lines per page


@router.get("/money")
def money_page(request: Request, acct: str = "", f: str = "", msg: str = "", pg: int = 1):
    """pg: which page of the account's lines, PER_PAGE at a time, newest first."""
    with session_scope() as s:
        if not lv.has_ledger(s):
            return RedirectResponse("/accounts", status_code=303)
        accts = lv.my_accounts(s)
        cur = next((a for a in accts if a.code == acct), accts[0] if accts else None)
        history = lv.balance_points(s, cur.code) if cur else []
        if f and cur:  # a kind of line is only known with its details: read them all, then page
            every = [x for x in lv.account_lines(s, cur.code, limit=len(history)) if x.kind == f]
            n_shown = len(every)
        else:
            n_shown = len(history)
        pages = max(1, -(-n_shown // PER_PAGE))
        pg = min(max(1, pg), pages)
        if f and cur:
            shown = every[(pg - 1) * PER_PAGE : pg * PER_PAGE]
        else:
            shown = lv.account_lines(s, cur.code, limit=PER_PAGE, offset=(pg - 1) * PER_PAGE) if cur else []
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
        points = [(d.isoformat(), b) for d, b in history]
        coming = rec_svc.upcoming(s)
        return templates.TemplateResponse(
            request,
            "money.html",
            {
                "active": "/money",
                "groups": groups,
                "cur": cur,
                "lines": shown,
                "n_shown": n_shown,
                "pg": pg,
                "pages": pages,
                "per_page": PER_PAGE,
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
