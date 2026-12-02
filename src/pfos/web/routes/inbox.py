"""Inbox: one queue for every question, one question open at a time.

Each answer posts to the page that already owns it (Waiting, Shares, People, Train) with next=/inbox,
so there is one way to save each kind of answer; the Inbox only decides what to ask next.
"""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos.db.session import session_scope
from pfos.match import failed
from pfos.parakh import l5_recurring
from pfos.people import service as people
from pfos.tagging import engine, local_ai, train
from pfos.views import inbox
from pfos.web.routes.review import _parents
from pfos.web.routes.transactions import setas_options
from pfos.web.templating import templates

router = APIRouter()


def queue(s) -> list[inbox.Item]:
    """Every open question. Kept until the data changes (pfos.db.session.generation), so moving between pages
    costs nothing; the first page after a change builds it again."""
    kept = inbox.kept_queue()
    if kept is not None:
        return kept
    items = _build_queue(s)
    s.info.setdefault("on_commit", []).append(lambda: inbox.keep_queue(items))
    return items


def _build_queue(s) -> list[inbox.Item]:
    skipped = train.skipped()
    series = l5_recurring.cards(s)
    in_series = {i for sr in series for i in sr.ids}
    cats = []
    for g in train.groups(s):  # a line in a series is asked about on the series card, not again here
        if g["gid"] in skipped:
            continue
        if in_series & set(g["ids"]):
            keep = [r for r in g["rows"] if r["id"] not in in_series]
            if not keep:
                continue
            g = {**g, "rows": keep, "ids": [r["id"] for r in keep], "count": len(keep),
                 "total": sum(r["amount"] for r in keep)}  # fmt: skip
        cats.append(g)
    people_cards, cats = inbox.person_cards(cats)
    return inbox.collect(s, cats, series, people_cards)


@router.get("/inbox")
def inbox_page(request: Request, q: str = "", msg: str = "", e: int = 0, t: int = 0, p: str = "", g: str = ""):
    """q: a question's id; or e (a ledger entry, from Money), t (a statement row) or p (a person, from People):
    the question about it opens first. g: a kind of question (its card at the top); its first question opens."""
    ai_setup = local_ai.state()  # before the session: it may save the chosen model (its own write)
    with session_scope() as s:
        items = queue(s)
        cur = next((i for i in items if i.id == q), None)
        if cur is None and (e or t or p):
            cur = inbox.find(s, items, entry=e, txn=t, person=p)
            if cur is None and not msg:
                msg = "That question is already answered. Here is the next one."
        if cur is None and not (q or e or t or p or g):
            g = inbox.last_kind()  # back from an answer: stay on the kind you were working on
        if cur is None and g:
            cur = next((i for i in items if inbox.family(i.kind) == g), None)
        cur = cur or (items[0] if items else None)
        groups: list[tuple[str, list[inbox.Item]]] = []
        for i in items:
            if not groups or groups[-1][0] != i.group:
                groups.append((i.group, []))
            groups[-1][1].append(i)
        # one card per kind of question; the list shows the kind of the open question
        tabs = [
            dict(kind=inbox.family(its[0].kind), label=label, count=len(its),
                 total=sum(abs(i.amount_paise) for i in its), about=inbox.ABOUT.get(inbox.family(its[0].kind), ""))
            for label, its in groups
        ]  # fmt: skip
        shown = [i for i in items if cur is not None and i.group == cur.group]
        if cur is not None:
            inbox.remember_kind(inbox.family(cur.kind))
        idx = shown.index(cur) if cur in shown else -1
        nxt_item = shown[idx + 1] if 0 <= idx < len(shown) - 1 else None
        if nxt_item is None and cur is not None:  # the last of its kind: on to the next kind
            later = [i for i in items if i.group != cur.group and items.index(i) > items.index(cur)]
            nxt_item = later[0] if later else None
        return templates.TemplateResponse(
            request,
            "inbox.html",
            {
                "active": "/inbox",
                "items": items,
                "groups": groups,
                "cur": cur,
                "prev": shown[idx - 1].id if idx > 0 else "",
                "next": nxt_item.id if nxt_item is not None else "",
                "tabs": tabs,
                "shown": shown,
                "setas": setas_options(s) if cur is not None and cur.kind in ("category", "series") else None,
                "parents": _parents(s) if cur is not None and cur.kind == "category" else {},
                "series_values": {k: l5_recurring.value_for(s, k) for k, _ in cur.data.choices}
                if cur is not None and cur.kind == "series"
                else {},
                "lines": {v.person.key: v.lines for v in people.views(s)}
                if cur is not None and cur.kind == "person"
                else {},
                "msg": msg,
                "person_choices": inbox.PERSON_CHOICES,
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


@router.post("/inbox/series")
async def series_answer(request: Request):
    """A series card: one answer for every line in it, and (Remember) a series rule for the ones to come."""
    f = await request.form()
    sid = str(f.get("sid", ""))
    with session_scope() as s:
        sr = next((x for x in l5_recurring.cards(s) if l5_recurring.series_id_of(x) == sid), None)
        if sr is None:
            return RedirectResponse("/inbox?msg=" + quote("That series is already answered."), status_code=303)
        if f.get("answer") == "skip":
            l5_recurring.skip(sid)
            return RedirectResponse("/inbox?msg=" + quote("Skipped; its lines stay in the Inbox."), status_code=303)
        choice = str(f.get("choice", ""))
        value = str(f.get("other", "")) if choice == "other" else (l5_recurring.value_for(s, choice) if choice else "")
        if "|" not in value or value.startswith("unclassified|"):
            return RedirectResponse("/inbox?msg=" + quote("Pick an answer first."), status_code=303)
        key = choice if choice != "other" else ""
        n, more = l5_recurring.save_answer(s, sr, value, remember=f.get("remember") == "1", key=key)
    inbox.forget()
    msg = f"Saved for {n} payment{'s' if n != 1 else ''}." + (f" The rule also sorted {more} more." if more else "")
    return RedirectResponse("/inbox?msg=" + quote(msg), status_code=303)


@router.post("/inbox/person")
async def person_answer(request: Request):
    """A person card: who this person is to you decides every line with them, both ways."""
    from sqlalchemy import select

    from pfos.db.models import Transaction
    from pfos.parakh.record import record_answer
    from pfos.tagging.learned import PROTECTED, learn
    from pfos.web.routes.transactions import _apply_setas

    f = await request.form()
    key, choice = str(f.get("key", "")), str(f.get("choice", ""))
    pick = next((c for c in inbox.PERSON_CHOICES if c[0] == choice), None)
    ids = {int(x) for x in str(f.get("ids", "")).split(",") if x.isdigit()}
    if not key or pick is None or not ids:
        return RedirectResponse("/inbox?msg=" + quote("Pick an answer first."), status_code=303)
    with session_scope() as s:
        lines = [
            t
            for t in s.scalars(select(Transaction).where(Transaction.id.in_(ids), Transaction.counterparty_key == key))
            if t.review_status != "reviewed" and t.tag_source not in PROTECTED
        ]
        if choice == "shop":  # not a person after all: the card comes back as a shop's category card
            for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == key)):
                t.counterparty_kind = "business"
            msg = "Marked as a shop. Pick its category on the next card."
        else:
            values = {"out": l5_recurring.value_for(s, pick[2]), "in": l5_recurring.value_for(s, pick[3])}
            done = 0
            first: dict[str, Transaction] = {}
            for t in lines:
                value = values[t.direction]
                if not _apply_setas(s, t, value):
                    if f"{t.txn_type}|{t.category_id or ''}" != value:
                        continue
                    t.review_status, t.tag_source, t.tag_confidence = "reviewed", "owner", 1.0
                t.ai_suggestion = ""
                record_answer(s, t, "L8", "owner", f"Your answer: {pick[1]}", 1.0,
                              key=pick[2] if t.direction == "out" else pick[3])  # fmt: skip
                first.setdefault(t.direction, t)
                done += 1
            s.flush()
            more = 0
            if f.get("remember") == "1":
                for t in first.values():
                    more += learn(s, t, note_answer=False)
            msg = f"Saved for {done} line{'s' if done != 1 else ''}." + (
                f" Your rule sorted {more} more." if more else ""
            )
    inbox.forget()
    return RedirectResponse("/inbox?msg=" + quote(msg), status_code=303)
