"""Inbox: every question the app cannot answer alone, in one queue.

Sources: rows waiting for their other side (match.waiting), friends' payments that match no loan
(match.shares), people to name or join (people.service), and payees whose category needs a check
(tagging.train, passed in by the route because that module is untyped V0 code).
"""

from __future__ import annotations

import hashlib
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import groupby
from typing import Any

from sqlalchemy.orm import Session

from pfos import config
from pfos.match import failed, shares, waiting
from pfos.people import service as people


@dataclass
class PersonShares:
    """Several payments from one friend with nothing to match them to: one question for all of them."""

    person_key: str
    person_name: str
    payments: list[Any]  # shares.Unexplained, oldest first
    amount_paise: int

    @property
    def entry_ids(self) -> list[int]:
        return [u.entry_id for u in self.payments]


@dataclass
class Item:
    id: str  # stable within a refresh, safe in a URL
    kind: str  # waiting | share | shares (one friend, several payments) | person | category
    group: str  # heading in the queue
    title: str
    amount_paise: int
    sub: str
    data: Any = None  # the source object (Group, Unexplained, Question, train dict)
    extra: dict[str, Any] = field(default_factory=dict)


def family(kind: str) -> str:
    """The kind card a question sits under ("shares", one friend's several payments, is under "share")."""
    return "share" if kind == "shares" else kind


GROUPS = {
    "waiting": "Where money went or came from",
    "share": "Money from friends",
    "person": "People to name or join",
    "category": "Payees to put in a category",
    "failed": "Payments that failed and came back",
    "series": "Payments that repeat",
    "people": "Money with people",
}

# One line on each kind's card: what answering it does.
ABOUT = {
    "failed": "Money that left and came back: count neither",
    "series": "One answer for every month, and the months to come",
    "people": "Who someone is to you sorts all their payments",
    "waiting": "The other side of a transfer or payment",
    "share": "A friend sent money: paying back, lending, or a share?",
    "person": "Names that may be one person: join them in one step",
    "category": "Shops and payees to put in a category",
}

# A person card's answers: (id, label, key for money out, key for money in). "shop" turns the card into a
# category card: the payee is a shop after all.
PERSON_CHOICES = (
    ("family", "Family", "people.family_support", "income.gift"),
    ("friend", "A friend: money I lent, or they paid me back", "people.lent", "people.lent_repaid"),
    ("own", "My own account (in another bank or app)", "transfer.own_account", "transfer.own_account"),
    ("rent", "Rent", "housing.rent", "income.rental"),
    ("help", "Wages: maid, cook, driver (or my salary)", "housing.help", "income.salary"),
    ("shop", "Not a person: it's a shop", "", ""),
)


def person_cards(category_groups: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Payee cards for people, merged into one card per person (both directions, every UPI handle); returns
    (person cards, the other payee cards)."""
    people: dict[str, dict[str, Any]] = {}
    rest = []
    for g in category_groups:
        if g.get("kind") != "person":
            rest.append(g)
            continue
        p = people.setdefault(g["key"], {"key": g["key"], "name": g["name"], "rows": [], "ids": [], "out": 0, "in": 0})
        p["rows"] += [{**r, "dir": g["dir"]} for r in g["rows"]]
        p["ids"] += g["ids"]
        p[g["dir"]] += g["total"]
    for p in people.values():
        p["rows"].sort(key=lambda r: r["date"], reverse=True)
        p["total"] = p["out"] + p["in"]
    return sorted(people.values(), key=lambda p: -p["total"]), rest


def _h(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def _span(a: date, b: date) -> str:
    return a.strftime("%d %b %Y") if a == b else f"{a.strftime('%d %b')} to {b.strftime('%d %b %Y')}"


def collect(
    s: Session,
    category_groups: list[dict[str, Any]] | None = None,
    series: list[Any] | None = None,
    people_cards: list[dict[str, Any]] | None = None,
) -> list[Item]:
    items: list[Item] = []
    for pc in people_cards or []:
        parts = [
            f"{pc['out'] / 100:,.0f} paid" if pc["out"] else "",
            f"{pc['in'] / 100:,.0f} received" if pc["in"] else "",
        ]
        items.append(
            Item(
                id="m" + _h(pc["key"]),
                kind="people",
                group=GROUPS["people"],
                title=pc["name"],
                amount_paise=pc["total"],
                sub=f"{len(pc['rows'])} line{'s' if len(pc['rows']) != 1 else ''}, ₹"
                + ", ₹".join(x for x in parts if x),
                data=pc,
            )
        )
    for p in failed.questions(s):
        items.append(
            Item(
                id="f" + _h(p.key),
                kind="failed",
                group=GROUPS["failed"],
                title=p.account,
                amount_paise=p.amount_paise,
                sub=f"left {p.out_date:%d %b}, back {p.in_date:%d %b %Y}" + (", same reference" if p.sure else ""),
                data=p,
            )
        )
    for sr in series or []:  # one answer settles every line in the series, and the ones to come
        items.append(
            Item(
                id="r" + _h(sr.key, sr.direction, str(sr.usual_paise)),
                kind="series",
                group=GROUPS["series"],
                title=sr.name,
                amount_paise=sr.total_paise,
                sub=f"{sr.frequency}, {sr.count} times, {_span(sr.first, sr.last)}",
                data=sr,
            )
        )
    for g in waiting.waiting_groups(s):
        n = len(g.rows)
        verb = "left" if g.direction == "out" else "came into"
        where = g.accounts[0] if len(g.accounts) == 1 else f"{len(g.accounts)} accounts"
        opts = waiting.options(s, g)
        items.append(
            Item(
                id="w" + _h(g.key, g.direction),
                kind="waiting",
                group=GROUPS["waiting"],
                title=g.key or "No payee name",
                amount_paise=g.total_paise,
                sub=f"{_span(g.first, g.last)}, {n} row{'s' if n != 1 else ''}, {verb} {where}",
                data=g,
                extra={"optgroups": [(name, list(it)) for name, it in groupby(opts, key=lambda o: o.group)]},
            )
        )
    asks: dict[str, str] = {}  # person key -> the "same person?" question to answer before their money
    for q in people.questions(s):
        keys = sorted(p.key for p in q.people)
        qid = "p" + _h(q.kind, *keys)
        if q.kind == "same?":
            asks.update((k, qid) for k in keys)
        items.append(
            Item(
                id=qid,
                kind="person",
                group=GROUPS["person"],
                title=" and ".join(p.name for p in q.people)
                if len(q.people) == 2
                else f"{q.people[0].name} + {len(q.people) - 1} more",
                amount_paise=0,
                sub="Same person?" if q.kind == "same?" else "Who is who?",
                data=q,
            )
        )
    open_shares = shares.unexplained(s)
    share_ctx = (  # my payments they could belong to, read once for the whole list, not once per question
        shares.context(s, min(u.date for u in open_shares) - timedelta(days=people.PAID_BACK_DAYS))
        if open_shares
        else []
    )
    share_to = shares.payees(s, share_ctx) if open_shares else {}
    plain: dict[str, list[shares.Unexplained]] = defaultdict(list)  # nothing to suggest: asked per person
    for u in open_shares:
        bills = shares.suggestions(s, u, ctx=share_ctx, to=share_to)
        best = shares.best_guess(bills)
        if best is None and not any(b.mine for b in bills):
            plain[u.person_key].append(u)
            continue
        items.append(
            Item(
                id=f"s{u.entry_id}",
                kind="share",
                group=GROUPS["share"],
                title=u.person_name,
                amount_paise=u.amount_paise,
                sub=u.date.strftime("%d %b %Y") + ", " + _share_hint(best, bills),
                data=u,
                extra={"bills": bills, "best": best, "join_first": asks.get(u.person_key, "")},
            )
        )
    for key, us in plain.items():
        if len(us) == 1:
            u = us[0]
            bills = shares.suggestions(s, u, ctx=share_ctx, to=share_to)
            items.append(
                Item(
                    id=f"s{u.entry_id}",
                    kind="share",
                    group=GROUPS["share"],
                    title=u.person_name,
                    amount_paise=u.amount_paise,
                    sub=u.date.strftime("%d %b %Y") + ", no clear match",
                    data=u,
                    extra={"bills": bills, "best": None, "join_first": asks.get(key, "")},
                )
            )
            continue
        us.sort(key=lambda u: u.date)
        total = sum(u.amount_paise for u in us)
        items.append(
            Item(
                id="sp" + _h(key),
                kind="shares",
                group=GROUPS["share"],
                title=us[0].person_name,
                amount_paise=total,
                sub=f"{len(us)} payments, {_span(us[0].date, us[-1].date)}, no clear match",
                data=PersonShares(key, us[0].person_name, us, total),
                extra={"join_first": asks.get(key, "")},
            )
        )
    for cg in category_groups or []:
        items.append(
            Item(
                id="c" + _h(str(cg.get("gid", ""))),
                kind="category",
                group=GROUPS["category"],
                title=str(cg.get("name") or cg.get("key") or "Payee"),
                amount_paise=int(cg.get("total", 0) or 0),
                sub=f"{cg.get('count', 0)} row(s), best guess: {cg.get('label') or 'none yet'}",
                data=cg,
            )
        )
    # the question covering the most money first: groups by their biggest question, then biggest first within
    top: dict[str, int] = {}
    for i in items:
        top[i.group] = max(top.get(i.group, 0), abs(i.amount_paise))
    first = GROUPS["person"]  # joining names first: it merges their history, and answers some money questions
    items.sort(key=lambda i: (i.group != first, -top[i.group], i.group, -abs(i.amount_paise)))
    _remember(len(items))
    return items


def _share_hint(best: shares.Bill | None, bills: list[shares.Bill]) -> str:
    """One line for the list: the strongest evidence for a friend's payment, or that there is none."""
    if best is not None and best.mine:
        return f"you paid them the same {'before' if best.mine < 0 else 'after'}"
    if best is not None:
        return f"fits a bill split {best.ways} ways"
    if any(b.mine for b in bills):
        return "you paid them other amounts around then"
    return "no clear match"


def find(s: Session, items: list[Item], entry: int = 0, txn: int = 0, person: str = "") -> Item | None:
    """The question about this ledger entry (a line on Money), statement row, or person, if one is open."""
    from sqlalchemy import select

    from pfos.db.ledger_tables import PostingRow, StatementLineRow

    txns = {txn} if txn else set()
    if entry:  # the statement rows behind a ledger entry
        q = (
            select(StatementLineRow.legacy_transaction_id)
            .join(PostingRow, PostingRow.statement_line_id == StatementLineRow.id)
            .where(PostingRow.entry_id == entry)
        )
        txns |= {x for (x,) in s.execute(q) if x}
    for i in items:
        d = i.data
        if entry and i.kind == "waiting" and entry in d.entry_ids:
            return i
        if entry and i.kind == "share" and d.entry_id == entry:
            return i
        if entry and i.kind == "shares" and entry in d.entry_ids:
            return i
        if txns:
            ids = (
                {d.out_id, d.in_id}
                if i.kind == "failed"
                else set(d["ids"] if isinstance(d, dict) else getattr(d, "ids", []))
            )
            if ids & txns:
                return i
        if person:
            if i.kind == "person" and any(p.key == person for p in d.people):
                return i
            if i.kind in ("share", "shares") and d.person_key == person:
                return i
            if i.kind == "people" and d["key"] == person:
                return i
    return None


def first_of_groups(items: list[Item]) -> dict[str, str]:
    """Each group's first question id, so a list of groups can link straight to it."""
    out: dict[str, str] = {}
    for i in items:
        out.setdefault(i.group, i.id)
    return out


# Menu badge: the count from the last time a page built the queue (building it can write, and the
# menu is drawn inside other pages' database sessions, so it never builds the queue itself).
_cache: dict[str, tuple[float, int]] = {}
TTL_SECONDS = 600.0


def _remember(n: int) -> None:
    _cache[str(config.DB_PATH)] = (time.monotonic(), n)


def badge() -> int:
    hit = _cache.get(str(config.DB_PATH))
    if hit is None or time.monotonic() - hit[0] > TTL_SECONDS:
        return 0
    return hit[1]


def forget() -> None:
    _cache.pop(str(config.DB_PATH), None)
    _queues.pop(str(config.DB_PATH), None)


_kinds: dict[str, str] = {}  # the kind of question last open, per database


def remember_kind(kind: str) -> None:
    _kinds[str(config.DB_PATH)] = kind


def last_kind() -> str:
    return _kinds.get(str(config.DB_PATH), "")


# The question list itself, kept with the data's generation it was built at (see pfos.db.session.generation).
_queues: dict[str, tuple[int, list[Item]]] = {}


def kept_queue() -> list[Item] | None:
    from pfos.db.session import generation

    hit = _queues.get(str(config.DB_PATH))
    return hit[1] if hit is not None and hit[0] == generation() else None


def keep_queue(items: list[Item]) -> None:
    """Called once the session that built the list has committed (its own writes counted)."""
    from pfos.db.session import generation

    _queues[str(config.DB_PATH)] = (generation(), items)
