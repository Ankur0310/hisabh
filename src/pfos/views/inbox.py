"""Inbox: every question the app cannot answer alone, in one queue.

Sources: rows waiting for their other side (match.waiting), friends' payments that match no loan
(match.shares), people to name or join (people.service), and payees whose category needs a check
(tagging.train, passed in by the route because that module is untyped V0 code).
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import date
from itertools import groupby
from typing import Any

from sqlalchemy.orm import Session

from pfos import config
from pfos.match import failed, shares, waiting
from pfos.people import service as people


@dataclass
class Item:
    id: str  # stable within a refresh, safe in a URL
    kind: str  # waiting | share | person | category
    group: str  # heading in the queue
    title: str
    amount_paise: int
    sub: str
    data: Any = None  # the source object (Group, Unexplained, Question, train dict)
    extra: dict[str, Any] = field(default_factory=dict)


GROUPS = {
    "waiting": "Where money went or came from",
    "share": "Friends paying their share",
    "person": "People to name or join",
    "category": "Payees to put in a category",
    "failed": "Payments that failed and came back",
    "series": "Payments that repeat",
}


def _h(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def _span(a: date, b: date) -> str:
    return a.strftime("%d %b %Y") if a == b else f"{a.strftime('%d %b')} to {b.strftime('%d %b %Y')}"


def collect(
    s: Session, category_groups: list[dict[str, Any]] | None = None, series: list[Any] | None = None
) -> list[Item]:
    items: list[Item] = []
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
    for u in shares.unexplained(s):
        bills = shares.suggestions(s, u)
        best = next((b for b in bills if b.ways), None)
        items.append(
            Item(
                id=f"s{u.entry_id}",
                kind="share",
                group=GROUPS["share"],
                title=u.person_name,
                amount_paise=u.amount_paise,
                sub=u.date.strftime("%d %b %Y")
                + (f", fits a bill split {best.ways} ways" if best else ", no matching bill"),
                data=u,
                extra={"bills": bills, "best": best},
            )
        )
    for q in people.questions(s):
        keys = sorted(p.key for p in q.people)
        items.append(
            Item(
                id="p" + _h(q.kind, *keys),
                kind="person",
                group=GROUPS["person"],
                title=" and ".join(p.name for p in q.people[:2]) + ("…" if len(q.people) > 2 else ""),
                amount_paise=0,
                sub="Same person?" if q.kind == "same?" else "Who is who?",
                data=q,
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
    _remember(len(items))
    return items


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
