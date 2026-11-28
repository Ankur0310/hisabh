"""Ledger pages (Phase 2): rows waiting for their other side, answered once per payee (or per row)."""

from itertools import groupby
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.match import waiting
from pfos.web.templating import templates

router = APIRouter()

OUTCOME = {
    "moved": "{n} row(s) moved",
    "joined": "{n} joined with your other account's line into one transfer",
    "history": "{n} dated before that account's statements, kept as history",
    "in transit": "{n} on the way: the other account's line was not found yet",
}


@router.get("/ledger/waiting")
def waiting_page(request: Request, msg: str = ""):
    with session_scope() as s:
        groups = waiting.waiting_groups(s)
        cards = []
        for g in groups:
            opts = waiting.options(s, g)
            cards.append(
                {"g": g, "optgroups": [(name, list(items)) for name, items in groupby(opts, key=lambda o: o.group)]}
            )
        return templates.TemplateResponse(
            request,
            "waiting.html",
            {"active": "/ledger/waiting", "cards": cards, "n_rows": sum(len(g.rows) for g in groups), "msg": msg},
        )


@router.post("/ledger/waiting")
def waiting_answer(
    direction: Annotated[str, Form()],
    key: Annotated[str, Form()] = "",
    target: Annotated[str, Form()] = "",
    label: Annotated[str, Form()] = "",
    remember: Annotated[str, Form()] = "",
    scope: Annotated[str, Form()] = "all",
    ids: Annotated[list[int] | None, Form()] = None,
    back: Annotated[str, Form(alias="next")] = "",
):
    base = "/inbox" if back == "/inbox" else "/ledger/waiting"
    if not target:
        return RedirectResponse(base + "?msg=" + quote("Pick an answer first."), status_code=303)
    if scope == "ticked" and not ids:
        return RedirectResponse(base + "?msg=" + quote("Tick at least one row, or choose 'all rows'."), status_code=303)
    with session_scope() as s:
        done = waiting.answer(
            s, key, direction, target, label, remember=bool(remember), entry_ids=ids if scope == "ticked" else None
        )
    parts = [OUTCOME.get(k, "{n} " + k).format(n=v) for k, v in done.items()]
    return RedirectResponse(
        base + "?msg=" + quote(f"Saved ({label or target}): " + "; ".join(parts) + "."), status_code=303
    )
