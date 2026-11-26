"""People page: one person across all their names, who owes what, and questions to the owner."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.people import service as people
from pfos.web.templating import templates

router = APIRouter()


def _back(msg: str) -> RedirectResponse:
    return RedirectResponse("/people?msg=" + quote(msg), status_code=303)


@router.get("/people")
def people_page(request: Request, msg: str = ""):
    with session_scope() as s:
        vs = people.views(s)
        qs = people.questions(s)
        lines_by_person = {v.person.key: v.lines for v in vs}
        return templates.TemplateResponse(
            request,
            "people.html",
            {
                "active": "/people",
                "views": vs,
                "questions": qs,
                "lines": lines_by_person,
                "owes_me": sum(v.owes_me for v in vs if v.owes_me > 0),
                "i_owe": sum(v.i_owe for v in vs if v.i_owe > 0),
                "msg": msg,
            },
        )


@router.post("/people/same")
def same(keep: Annotated[str, Form()], drop: Annotated[str, Form()]):
    with session_scope() as s:
        moved = people.merge(s, keep, drop)
        people.rebuild_obligations(s)
    return _back(f"Merged: {moved} line(s) moved. You won't be asked about these two again.")


@router.post("/people/different")
def different(a: Annotated[str, Form()], b: Annotated[str, Form()]):
    with session_scope() as s:
        people.mark_different(s, a, b)
    return _back("Noted: different people. You won't be asked again.")


@router.post("/people/rename")
def rename(key: Annotated[str, Form()], name: Annotated[str, Form()]):
    if not name.strip():
        return _back("Type a name first.")
    with session_scope() as s:
        people.rename(s, key, name)
    return _back(f"Saved the name {name.strip()}.")
