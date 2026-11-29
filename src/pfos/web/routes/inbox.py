"""Inbox: one queue for every question, one question open at a time.

Each answer posts to the page that already owns it (Waiting, Shares, People, Train) with next=/inbox,
so there is one way to save each kind of answer; the Inbox only decides what to ask next.
"""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.match import failed
from pfos.people import service as people
from pfos.tagging import engine, local_ai, train
from pfos.views import inbox
from pfos.web.routes.transactions import setas_options
from pfos.web.templating import templates

router = APIRouter()


def queue(s) -> list[inbox.Item]:
    skipped = train.skipped()
    cats = [g for g in train.groups(s) if g["gid"] not in skipped]
    return inbox.collect(s, cats)


@router.get("/inbox")
def inbox_page(request: Request, q: str = "", msg: str = ""):
    ai_setup = local_ai.state()  # before the session: it may save the chosen model (its own write)
    with session_scope() as s:
        items = queue(s)
        cur = next((i for i in items if i.id == q), items[0] if items else None)
        idx = items.index(cur) if cur else -1
        groups: list[tuple[str, list[inbox.Item]]] = []
        for i in items:
            if not groups or groups[-1][0] != i.group:
                groups.append((i.group, []))
            groups[-1][1].append(i)
        return templates.TemplateResponse(
            request,
            "inbox.html",
            {
                "active": "/inbox",
                "items": items,
                "groups": groups,
                "cur": cur,
                "prev": items[idx - 1].id if idx > 0 else "",
                "next": items[idx + 1].id if 0 <= idx < len(items) - 1 else "",
                "setas": setas_options(s) if cur is not None and cur.kind == "category" else None,
                "lines": {v.person.key: v.lines for v in people.views(s)}
                if cur is not None and cur.kind == "person"
                else {},
                "msg": msg,
                "ai_setup": ai_setup,
                "run": dict(engine.STATUS),
            },
        )


@router.post("/failed/answer")
def failed_answer(
    out_id: int = Form(...), in_id: int = Form(...), answer: str = Form(""), back: str = Form("/inbox", alias="next")
):
    """A possible failed payment: yes marks both lines (counted as neither), no is remembered."""
    target = "/inbox"  # the only place that asks
    if answer == "yes":
        with session_scope() as s:
            ok = failed.mark(s, out_id, in_id)
        msg = "Marked as a failed payment: neither line counts." if ok else "Those lines have changed; nothing marked."
    else:
        failed.decline(f"{out_id}:{in_id}")
        msg = "Kept as two real payments."
    inbox.forget()
    return RedirectResponse(f"{target}?msg={quote(msg)}", status_code=303)
