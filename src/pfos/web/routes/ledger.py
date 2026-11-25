"""Ledger pages (Phase 2): rows waiting for their other side, answered once per payee."""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.match import waiting
from pfos.web.templating import templates

router = APIRouter()


@router.get("/ledger/waiting")
def waiting_page(request: Request, msg: str = ""):
    with session_scope() as s:
        groups = waiting.waiting_groups(s)
        cards = [{"g": g, "options": waiting.options(s, g)} for g in groups]
        return templates.TemplateResponse(
            request,
            "waiting.html",
            {
                "active": "/ledger/waiting",
                "cards": cards,
                "n_rows": sum(len(g.entry_ids) for g in groups),
                "msg": msg,
            },
        )


@router.post("/ledger/waiting")
def waiting_answer(
    key: str = Form(""),
    direction: str = Form(...),
    target: str = Form(...),
    label: str = Form(""),
    remember: str = Form(""),
):
    if not target:
        return RedirectResponse("/ledger/waiting?msg=" + quote("Pick an answer first."), status_code=303)
    with session_scope() as s:
        n = waiting.answer(s, key, direction, target, label, remember=bool(remember))
    return RedirectResponse(
        "/ledger/waiting?msg=" + quote(f"Saved. {n} row(s) moved to {label or target}."), status_code=303
    )
