"""People page: one person across all their names, who owes what, and questions to the owner."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.match import shares
from pfos.people import service as people
from pfos.web.templating import templates

router = APIRouter()


def _back(msg: str, nxt: str = "") -> RedirectResponse:
    return RedirectResponse(
        (nxt if nxt in ("/inbox", "/welcome/people") else "/people") + "?msg=" + quote(msg), status_code=303
    )


@router.get("/people")
def people_page(request: Request, msg: str = "", p: str = ""):
    with session_scope() as s:
        vs = people.views(s)
        qs = people.questions(s)
        lines_by_person = {v.person.key: v.lines for v in vs}
        vs.sort(key=lambda v: (-(v.owes_me > 0 or v.i_owe > 0), -max(v.owes_me, v.i_owe), v.person.name.lower()))
        cur = next((v for v in vs if v.person.key == p), vs[0] if vs else None)
        return templates.TemplateResponse(
            request,
            "people.html",
            {
                "active": "/people",
                "views": vs,
                "questions": qs,
                "asked": {p.key for q in qs for p in q.people},
                "cur": cur,
                "lines": lines_by_person,
                "owes_me": sum(v.owes_me for v in vs if v.owes_me > 0),
                "i_owe": sum(v.i_owe for v in vs if v.i_owe > 0),
                "msg": msg,
            },
        )


@router.post("/people/same")
def same(keep: Annotated[str, Form()], drop: Annotated[str, Form()], back: Annotated[str, Form(alias="next")] = ""):
    with session_scope() as s:
        moved = people.merge(s, keep, drop)
        people.rebuild_obligations(s)
    return _back(f"Merged: {moved} line(s) moved. You won't be asked about these two again.", back)


@router.post("/people/answer")
async def answer(request: Request):
    """One answer for a "same person?" or "who is who?" card: join the ticked names into one person (under the
    one name typed), noting the unticked ones as someone else; or keep everyone apart."""
    f = await request.form()
    everyone = [str(k) for k in f.getlist("all") if k]
    ticked = [str(k) for k in f.getlist("keys") if k and str(k) in everyone]
    name = str(f.get("name", "")).strip()
    if len(everyone) < 2:
        return _back("Nothing to answer.", "/inbox")
    with session_scope() as s:
        if f.get("answer") == "same":
            if len(ticked) < 2:
                return _back("Tick at least two names to join.", "/inbox")
            keep = ticked[0]
            moved = sum(people.merge(s, keep, k) for k in ticked[1:])
            if name:
                people.rename(s, keep, name)
            for k in everyone:
                if k not in ticked:
                    people.mark_different(s, keep, k)
            people.rebuild_obligations(s)
            msg = f"Joined {len(ticked)} names into one person{f' ({name})' if name else ''}: {moved} line(s) moved."
        else:
            for k in everyone:
                people._decide(s, "named", k)
            for i, a in enumerate(everyone):
                for b in everyone[i + 1 :]:
                    people.mark_different(s, a, b)
            msg = "Kept as different people. You won't be asked again."
    return _back(msg, "/inbox")


@router.post("/people/different")
def different(a: Annotated[str, Form()], b: Annotated[str, Form()], back: Annotated[str, Form(alias="next")] = ""):
    with session_scope() as s:
        people.mark_different(s, a, b)
    return _back("Noted: different people. You won't be asked again.", back)


@router.post("/people/rename")
def rename(key: Annotated[str, Form()], name: Annotated[str, Form()], back: Annotated[str, Form(alias="next")] = ""):
    if not name.strip():
        return _back("Type a name first.", back)
    with session_scope() as s:
        people.rename(s, key, name)
    return _back(f"Saved the name {name.strip()}.", back)


@router.get("/people/shares")
def shares_page(request: Request, msg: str = ""):
    with session_scope() as s:
        found = shares.unexplained(s)
        items = [{"u": u, "bills": shares.suggestions(s, u)} for u in found]
        return templates.TemplateResponse(
            request,
            "shares.html",
            {"active": "/people/shares", "items": items, "total": sum(u.amount_paise for u in found), "msg": msg},
        )


@router.post("/people/shares")
def shares_answer(
    entry_id: Annotated[int, Form()] = 0,
    entry_ids: Annotated[list[int] | None, Form()] = None,
    choice: Annotated[str, Form()] = "",
    back: Annotated[str, Form(alias="next")] = "",
):
    base = "/inbox" if back == "/inbox" else "/people/shares"
    if not choice:
        return RedirectResponse(base + "?msg=" + quote("Pick an answer first."), status_code=303)
    if entry_ids is not None or not entry_id:  # one friend, several payments, one answer
        if choice not in ("income", "before_history") or not entry_ids:
            return RedirectResponse(base + "?msg=" + quote("Tick at least one payment."), status_code=303)
        with session_scope() as s:
            open_now = {x.entry_id: x for x in shares.unexplained(s)}
            done = [open_now[i] for i in entry_ids if i in open_now]
            for x in done:
                shares.answer(s, x, choice)
        what = "a loan from before your statements" if choice == "before_history" else "gifts / other income"
        return RedirectResponse(
            base + "?msg=" + quote(f"Saved {len(done)} payment{'s' if len(done) != 1 else ''} as {what}."),
            status_code=303,
        )
    with session_scope() as s:
        u = next((x for x in shares.unexplained(s) if x.entry_id == entry_id), None)
        if u is None:
            return RedirectResponse(base + "?msg=" + quote("Already answered."), status_code=303)
        if choice.startswith("bill:"):
            bill = next((b for b in shares.suggestions(s, u) if b.entry_id == int(choice[5:])), None)
            if bill is None:
                return RedirectResponse(base + "?msg=" + quote("That bill is no longer a match."), status_code=303)
            shares.answer(s, u, "share", bill)
            if bill.mine:
                msg = f"Saved: money between you and {u.person_name}, settled by your {bill.date.strftime('%d %b')} payment."
            else:
                msg = f"Saved: {u.person_name}'s share of the {bill.date.strftime('%d %b')} bill. Your spend on it went down by the same amount."
        else:
            shares.answer(s, u, choice)
            msg = "Saved: " + (
                "a loan from before your statements." if choice == "before_history" else "a gift / other income."
            )
    return RedirectResponse(base + "?msg=" + quote(msg), status_code=303)
