"""Inbox questions as JSON for the new screens.

Each question carries a description of its answer form: where it posts, its hidden fields, and the choices,
lists, ticks and buttons it offers. The screen draws that form and posts it to the same handler the old page
used (/ledger/waiting, /people/shares, /train, ...), so every kind of answer is still saved one way.
"""

from typing import Any

from fastapi import APIRouter

from pfos.db.session import session_scope
from pfos.parakh import l5_recurring
from pfos.people import service as people
from pfos.tagging import engine, local_ai
from pfos.views import inbox
from pfos.web.routes.inbox import queue
from pfos.web.routes.review import _parents
from pfos.web.routes.transactions import setas_options

router = APIRouter(prefix="/api/v1")


def _r(paise: int) -> float:
    return round(paise / 100, 2)


def _d(day) -> str:
    return day.strftime("%d %b %Y")


def indian(n: int) -> str:
    """12,34,567: Indian digit grouping."""
    t = str(abs(n))
    if len(t) <= 3:
        return t
    head, tail = t[:-3], t[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def _inr0(paise: int) -> str:
    return "₹" + indian(round(abs(paise) / 100))


def _groups(options: list[tuple[str, list[tuple[str, str]]]]) -> list[dict]:
    return [{"label": g, "options": [{"value": v, "label": lbl} for v, lbl in opts]} for g, opts in options if opts]


def _share_label(b: Any) -> str:
    if b.mine < 0:
        return f"Paying you back: you paid them {_inr0(b.mine_paise)} on {b.date:%d %b} ({b.category})"
    if b.mine > 0:
        return f"They lent it to you: you paid them {_inr0(b.mine_paise)} back on {b.date:%d %b} ({b.category})"
    ways = f", split {b.ways} ways" if b.ways else ""
    return f"Their share of {b.name}, {b.date:%d %b}, {_inr0(b.total_paise)} ({b.category}){ways}"


def _question(s, it: inbox.Item, setas: dict, parents: dict, lines: dict) -> dict:
    q: dict[str, Any] = {
        "id": it.id,
        "kind": inbox.family(it.kind),
        "group": it.group,
        "title": it.title,
        "sub": it.sub,
        "amount": _r(it.amount_paise),
        "rows": [],
        "note": None,
        "joinFirst": it.extra.get("join_first") or None,
    }
    form: dict[str, Any] = {"hidden": {"next": "/inbox"}, "radios": None, "selects": [], "texts": [], "checks": []}
    k = it.kind
    if k == "waiting":
        g = it.data
        out = g.direction == "out"
        q["badge"] = "Where did it go?" if out else "Where did it come from?"
        n = len(g.rows)
        q["heading"] = (
            f"{_inr0(g.total_paise)} {'left' if out else 'came into'} {', '.join(g.accounts)} in {n} "
            f"payment{'s' if n != 1 else ''} {'to' if out else 'from'} “{g.key or 'no payee name'}”."
        )
        q["rows"] = [
            {
                "id": str(r.entry_id),
                "date": _d(r.date),
                "account": r.account,
                "text": r.text,
                "amount": _r(r.amount_paise),
            }
            for r in g.rows
        ]
        form.update(
            action="/ledger/waiting",
            tick={"name": "ids", "scopeField": "scope"},
            selects=[
                {
                    "name": "target",
                    "label": "Answer",
                    "placeholder": "Where did this money go?" if out else "Where did this money come from?",
                    "required": True,
                    "labelField": "label",
                    "groups": [
                        {"label": name, "options": [{"value": o.code, "label": o.label} for o in opts]}
                        for name, opts in it.extra["optgroups"]
                    ],
                }
            ],
            checks=[{"name": "remember", "value": "1", "label": "Remember for this payee", "checked": True}],
            buttons=[{"label": "Save answer", "primary": True}],
        )
        form["hidden"].update(key=g.key, direction=g.direction, label="", scope="all")
    elif k == "share":
        u, best = it.data, it.extra.get("best")
        q["badge"] = "Money from a friend"
        q["heading"] = f"{u.person_name} sent you {_inr0(u.amount_paise)} on {_d(u.date)}. What was it for?"
        q["rows"] = [
            {"id": str(u.entry_id), "date": _d(u.date), "account": "", "text": u.text, "amount": _r(u.amount_paise)}
        ]
        bills = it.extra.get("bills") or []
        bid = best.entry_id if best else 0
        own = [b for b in bills if b.mine and b.entry_id != bid]
        strong = [b for b in bills if not b.mine and b.strong and b.entry_id != bid]
        weak = [b for b in bills if not b.mine and not b.strong]
        opts: list[dict[str, Any]] = [{"value": f"bill:{b.entry_id}", "label": _share_label(b)} for b in own + strong]
        opts += [
            {"value": "income", "label": "A gift or other income"},
            {"value": "before_history", "label": "Paying back a loan from before my statements"},
        ]
        opts += [{"value": f"bill:{b.entry_id}", "label": _share_label(b), "more": True} for b in weak]
        form.update(
            action="/people/shares",
            guess={"label": _share_label(best) + ".", "name": "choice", "value": f"bill:{bid}"} if best else None,
            radios={"name": "choice", "label": "Or another answer" if best else "Pick an answer", "options": opts},
            buttons=[{"label": "Save answer", "primary": not best}],
        )
        form["hidden"]["entry_id"] = str(u.entry_id)
    elif k == "shares":
        ps = it.data
        q["badge"] = "Money from a friend"
        q["heading"] = (
            f"{ps.person_name} sent you {_inr0(ps.amount_paise)} in {len(ps.payments)} payments. What were they for?"
        )
        q["note"] = (
            f"None of them matches a payment of yours to {ps.person_name} or a bill you paid. "
            "One answer covers every ticked payment."
        )
        q["rows"] = [
            {"id": str(x.entry_id), "date": _d(x.date), "account": "", "text": x.text, "amount": _r(x.amount_paise)}
            for x in ps.payments
        ]
        form.update(
            action="/people/shares",
            tick={"name": "entry_ids", "checked": True},
            radios={
                "name": "choice",
                "label": "Pick an answer",
                "options": [
                    {"value": "income", "label": "Gifts or other income"},
                    {"value": "before_history", "label": "Paying back loans from before my statements"},
                ],
            },
            buttons=[{"label": "Save for ticked payments", "primary": True}],
        )
    elif k == "failed":
        p = it.data
        q["badge"] = "Failed payment?"
        q["heading"] = (
            f"{_inr0(p.amount_paise)} left {p.account} on {p.out_date:%d %b} and came back on "
            f"{_d(p.in_date)}. Did the payment fail?"
        )
        q["rows"] = [
            {
                "id": "out",
                "date": _d(p.out_date),
                "account": p.account,
                "text": p.out_text,
                "amount": -_r(p.amount_paise),
            },
            {"id": "in", "date": _d(p.in_date), "account": p.account, "text": p.in_text, "amount": _r(p.amount_paise)},
        ]
        q["note"] = (
            ("Both lines carry the same reference number. " if p.sure else "")
            + "If it failed, neither line counts as spending or income; the balance stays as the statement shows it."
            + (
                " You had tagged one of these lines yourself, so nothing changes unless you say yes."
                if p.owner_tagged
                else ""
            )
        )
        form.update(
            action="/failed/answer",
            buttons=[
                {"label": "Yes, it failed: count neither", "primary": True, "name": "answer", "value": "yes"},
                {"label": "No, these are two real payments", "name": "answer", "value": "no"},
            ],
        )
        form["hidden"].update(out_id=str(p.out_id), in_id=str(p.in_id))
    elif k == "person":
        pq = it.data
        two = len(pq.people) == 2
        q["badge"] = "Same person?" if pq.kind == "same?" else "Who is who?"
        q["heading"] = pq.why
        q["people"] = [
            {
                "key": p.key,
                "name": p.name,
                "lines": [
                    {"date": _d(day), "side": side, "text": text, "amount": _r(amt)}
                    for day, side, amt, text in lines.get(p.key, [])[:8]
                ],
                "more": max(0, len(lines.get(p.key, [])) - 8),
            }
            for p in pq.people
        ]
        form.update(
            action="/people/answer",
            hidden={"next": "/inbox", "all": [p.key for p in pq.people]},
            checks=[{"name": "keys", "value": p.key, "label": p.name, "checked": True} for p in pq.people],
            texts=[{"name": "name", "label": "Name for the joined person", "value": pq.people[0].name}],
            buttons=[
                {
                    "label": "Yes, the same person: join them" if two else "Join the ticked ones",
                    "primary": True,
                    "name": "answer",
                    "value": "same",
                },
                {
                    "label": "No, different people" if two else "They're all different people",
                    "name": "answer",
                    "value": "different",
                },
            ],
        )
        q["note"] = (
            "Joining puts the ticked names into one person, with all their lines and balances, under this name. "
            "Untick anyone who is someone else."
        )
    elif k == "series":
        sr = it.data
        q["badge"] = "A payment that repeats"
        q["heading"] = sr.describe() + ". What is it?"
        sign = 1 if sr.direction == "in" else -1
        q["rows"] = [
            {"id": str(i), "date": _d(o.day), "account": "", "text": o.name, "amount": sign * _r(o.amount_paise)}
            for i, o in enumerate(list(reversed(sr.lines))[:12])
        ]
        if sr.count > 12:
            q["note"] = f"and {sr.count - 12} more"
        values = {key: l5_recurring.value_for(s, key) for key, _ in sr.choices}
        opts = []
        for key, label in sr.choices:
            v = values.get(key, "")
            if v and not (v.endswith("|") and v.split("|")[0] in ("expense", "income")):
                hint = "most likely" if key in sr.suggests[:1] else None
                opts.append({"value": key, "label": label, "hint": hint})
        opts.append({"value": "other", "label": "Something else (choose below)"})
        form.update(
            action="/inbox/series",
            radios={"name": "choice", "label": "Pick an answer", "options": opts, "default": opts[0]["value"]},
            selects=[
                {
                    "name": "other",
                    "label": "Something else",
                    "placeholder": "Choose…",
                    "groups": _groups(setas[sr.direction]),
                    "showIf": {"field": "choice", "equals": "other"},
                }
            ],
            checks=[
                {
                    "name": "remember",
                    "value": "1",
                    "checked": True,
                    "label": f"Remember: future payments of about {_inr0(sr.usual_paise)} to {sr.name} get the same "
                    "answer (other amounts are still asked)",
                }
            ],
            buttons=[
                {"label": f"Save for all {sr.count}", "primary": True},
                {"label": "Not a series, ask me line by line", "name": "answer", "value": "skip", "skipChecks": True},
            ],
        )
        form["hidden"] = {"sid": f"{sr.key}|{sr.direction}|{sr.usual_paise}"}
    elif k == "people":
        pc = it.data
        q["badge"] = "Who is this?"
        parts = []
        if pc["out"]:
            parts.append(f"you paid {_inr0(pc['out'])}")
        if pc["in"]:
            parts.append(f"you received {_inr0(pc['in'])}")
        n = len(pc["rows"])
        q["heading"] = f"{pc['name']}: {' and '.join(parts)}, in {n} line{'s' if n != 1 else ''}. Who is this to you?"
        q["rows"] = [
            {
                "id": str(i),
                "date": _d(r["date"]),
                "account": r.get("account", ""),
                "text": r.get("text", ""),
                "amount": _r(r["amount"] if r["dir"] == "in" else -r["amount"]),
            }
            for i, r in enumerate(pc["rows"][:15])
        ]
        if n > 15:
            q["note"] = f"and {n - 15} more rows"
        form.update(
            action="/inbox/person",
            radios={
                "name": "choice",
                "label": f"{pc['name']} is",
                "options": [{"value": cid, "label": label} for cid, label, _o, _i in inbox.PERSON_CHOICES],
                "default": inbox.PERSON_CHOICES[0][0],
            },
            checks=[
                {
                    "name": "remember",
                    "value": "1",
                    "checked": True,
                    "label": f"Remember for {pc['name']}: future payments get the same answer",
                }
            ],
            buttons=[{"label": "Save answer", "primary": True}],
        )
        form["hidden"] = {"key": pc["key"], "ids": ",".join(str(i) for i in pc["ids"])}
    elif k == "category":
        c = it.data
        out = c["dir"] == "out"
        q["badge"] = "Which category?"
        n = c["count"]
        q["heading"] = (
            f"{c['name']}, {n} payment{'s' if n != 1 else ''} {'out' if out else 'in'}, {_inr0(c['total'])} in all. "
            "Which category?"
        )
        q["rows"] = [
            {
                "id": str(i),
                "date": _d(r["date"]),
                "account": r.get("account", ""),
                "text": r.get("text", ""),
                "amount": _r(r["amount"] if not out else -r["amount"]),
            }
            for i, r in enumerate(c["rows"][:15])
        ]
        if len(c["rows"]) > 15:
            q["note"] = f"and {len(c['rows']) - 15} more rows"
        if c.get("note"):
            q["paymentNote"] = c["note"]
        source = {"ai": ", from the local AI", "rule": ", from your rules"}.get(c.get("source", ""), "")
        new_opts = (
            [{"value": "new|expense", "label": "+ New expense category…"}]
            if out
            else [
                {"value": "new|income", "label": "+ New income category…"},
                {"value": "new|refund", "label": "+ New category (refund)…"},
            ]
        )
        form.update(
            action="/train",
            guess=None
            if c.get("must_choose")
            else {"label": c["label"], "hint": "Best guess" + source, "name": "v_0", "value": "ok"},
            selects=[
                {
                    "name": "c_0",
                    "label": "Choose a category" if c.get("must_choose") else "Or choose another",
                    "placeholder": "Choose…",
                    "groups": _groups(setas[c["dir"]]) + [{"label": "New", "options": new_opts}],
                },
                {
                    "name": "np_0",
                    "label": "Under",
                    "placeholder": "Top level (no parent)",
                    "groups": [
                        {
                            "label": "Categories",
                            "options": [
                                {"value": str(pid), "label": pname}
                                for pid, pname in parents["income" if not out else "expense"]
                            ],
                        }
                    ],
                    "showIf": {"field": "c_0", "prefix": "new|"},
                },
            ],
            texts=[
                {
                    "name": "nc_0",
                    "label": "New category name",
                    "placeholder": "e.g. Family",
                    "required": True,
                    "showIf": {"field": "c_0", "prefix": "new|"},
                }
            ],
            checks=[{"name": "r_0", "value": "1", "label": "Remember for this payee", "checked": True}],
            buttons=[{"label": "Save answer", "primary": bool(c.get("must_choose")), "name": "v_0", "value": "change"}],
        )
        form["hidden"].update(
            ids_0=",".join(str(i) for i in c["ids"]),
            gid_0=str(c["gid"]),
            s_0=str(c.get("value", "")),
            src_0=str(c.get("source", "")),
            lbl_0=str(c.get("label", "")),
        )
    q["form"] = form
    return q


@router.get("/inbox")
def inbox_json() -> dict:
    ai = local_ai.state()
    with session_scope() as s:
        items = queue(s)
        setas = setas_options(s) if any(i.kind in ("category", "series") for i in items) else {}
        parents = _parents(s) if any(i.kind == "category" for i in items) else {}
        lines = {v.person.key: v.lines for v in people.views(s)} if any(i.kind == "person" for i in items) else {}
        kinds: list[dict] = []
        for i in items:
            fam = inbox.family(i.kind)
            if not kinds or kinds[-1]["kind"] != fam:
                kinds.append({"kind": fam, "label": i.group, "count": 0, "total": 0, "about": inbox.ABOUT.get(fam, "")})
            kinds[-1]["count"] += 1
            kinds[-1]["total"] += _r(abs(i.amount_paise))
        return {
            "kinds": kinds,
            "questions": [_question(s, i, setas, parents, lines) for i in items],
            "ai": {
                "ready": ai.ready,
                "state": ai.state,
                "model": ai.chosen,
                "run": {k: v for k, v in engine.STATUS.items() if isinstance(v, (str, int, float, bool))},
            },
        }


@router.get("/ai")
def ai_json() -> dict:
    """The Local AI tab: setup, a run in progress, answers waiting for an OK, and what you taught it."""
    from pfos.web.routes.ai_setup import knowledge
    from pfos.web.routes.train import teach_context

    st = local_ai.state()
    pending = engine.pending_groups() if st.ready else 0
    proposals = []
    if engine.PROPOSALS:
        with session_scope() as s:
            setas = setas_options(s)
        for p in engine.PROPOSALS:
            cur = f"{p['txn_type']}|{p['cat_id'] or ''}"
            first = [{"value": cur, "label": p["label"]}]
            if p.get("alt_value"):
                first.append({"value": p["alt_value"], "label": f"{p['alt_label']} (its second choice)"})
            proposals.append(
                {
                    "gid": p["gid"],
                    "name": p["name"],
                    "text": p.get("text", ""),
                    "count": p["count"],
                    "total": _r(p["total"]),
                    "dir": p["dir"],
                    "sure": bool(p["sure"]),
                    "conf": round(float(p.get("conf") or 0), 2),
                    "value": cur,
                    "reason": p.get("reason") or "",
                    "why": p.get("why") or "",
                    "groups": [
                        {
                            "label": "Like your past answers" if p.get("source") == "similar" else "The AI's answers",
                            "options": first,
                        }
                    ]
                    + _groups(setas[p["dir"]]),
                }
            )
    t = teach_context()
    return {
        "state": st.state,
        "ready": st.ready,
        "chosen": st.chosen,
        "note": st.note,
        "error": st.error,
        "embed": st.embed,
        "memoryGb": st.memory_gb,
        "others": st.others,
        "models": [{"name": m.name, "label": m.label} for m in st.models],
        "recommended": list(st.recommended),
        "alternative": list(st.alternative),
        "pull": st.pull,
        "pending": pending,
        "run": {k: v for k, v in engine.STATUS.items() if isinstance(v, (str, int, float, bool))},
        "proposals": proposals,
        "facts": t["facts"],
        "learning": t["learning"],
        "smallLimit": t["small_limit"],
        "threshold": t["threshold"],
        "skipped": t["n_skipped"],
        "knows": knowledge(),
    }
