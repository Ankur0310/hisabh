"""People in the database: built from statement lines, corrected by the owner, balances from the ledger.

- sync(): creates or extends people from the lending lines, following identity.cluster(). Owner
  decisions always win: a merge or a "different people" answer is never undone by a later sync.
- Each person has two ledger accounts: Assets:Receivable:<key> (they owe me) and
  Liabilities:Payable:<key> (I owe them).
- Who owes what (obligations) is worked out from those ledger accounts, oldest first, so it always
  agrees with the balances.
- merge() moves a person's ledger lines to another person the ledger way (reversal + corrected entry).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pfos.db.ledger_tables import (
    EntryRow,
    LedgerAccountRow,
    ObligationRow,
    PersonAliasRow,
    PersonDecisionRow,
    PersonRow,
    PostingRow,
    SettlementRow,
)
from pfos.db.models import Transaction
from pfos.db.session import per_generation
from pfos.ledger.accounts import payable_code, receivable_code
from pfos.ledger.events import EventType
from pfos.ledger.obligations import Direction, Obligation, ObligationKind, apply_payment
from pfos.people.identity import Sighting, cluster, shared_keys, similar
from pfos.store import ledger as store
from pfos.tagging.counterparty import extract

LENDING = ("lent", "lent_repayment", "borrowed", "borrowed_repayment")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "person"


def sighting_of(t: Transaction) -> Sighting:
    cp = extract(t.raw_narration or "")
    return Sighting(t.counterparty_key or cp.key, (cp.vpa or "").lower(), t.counterparty_name or cp.name or "")


def lending_rows(s: Session) -> list[Transaction]:
    return list(
        s.scalars(
            select(Transaction).where(Transaction.txn_type.in_(LENDING)).order_by(Transaction.date, Transaction.id)
        )
    )


def _alias(s: Session, kind: str, value: str) -> PersonAliasRow | None:
    return s.scalar(select(PersonAliasRow).where(PersonAliasRow.kind == kind, PersonAliasRow.value == value))


def _final(s: Session, p: PersonRow | None) -> PersonRow | None:
    seen: set[int] = set()
    while p is not None and p.merged_into_id is not None and p.id not in seen:
        seen.add(p.id)
        p = s.get(PersonRow, p.merged_into_id)
    return p


def _node_alias(node: str) -> tuple[str, str]:
    kind, value = node.split(":", 1)
    return ("upi", value.lower()) if kind == "upi" else ("name", value.upper())


def _new_person(s: Session, name: str) -> PersonRow:
    base = _slug(name)
    key, n = base, 2
    while s.scalar(select(PersonRow.id).where(PersonRow.key == key)) is not None:
        key, n = f"{base}-{n}", n + 1
    p = PersonRow(key=key, name=name)
    s.add(p)
    s.flush()
    return p


def sync(s: Session) -> dict[str, int]:
    """Create or extend people from the lending lines. Idempotent; never undoes owner decisions."""
    rows = lending_rows(s)
    sights = [sighting_of(t) for t in rows]
    out = {"people_created": 0, "aliases_added": 0, "shared_names": len(shared_keys(sights))}
    for c in cluster(sights):
        owners = {
            p.id: p
            for n in c.nodes
            if (a := _alias(s, *_node_alias(n))) and (p := _final(s, s.get(PersonRow, a.person_id)))
        }
        if len(owners) > 1:
            continue  # the owner said these are different people; leave as is
        person = next(iter(owners.values())) if owners else None
        if person is None:
            person = _new_person(s, c.name.title() if c.name.isupper() else c.name)
            out["people_created"] += 1
        for n in sorted(c.nodes):
            kind, value = _node_alias(n)
            if _alias(s, kind, value) is None:
                s.add(PersonAliasRow(person_id=person.id, kind=kind, value=value, confirmed=False))
                out["aliases_added"] += 1
    s.flush()
    return out


def resolve(s: Session, key: str, upi: str) -> PersonRow | None:
    """The person behind a statement line: by UPI id first, then by name key (if not shared)."""
    if upi and (a := _alias(s, "upi", upi.lower())):
        return _final(s, s.get(PersonRow, a.person_id))
    if key and (a := _alias(s, "name", key.upper())):
        return _final(s, s.get(PersonRow, a.person_id))
    return None


def person_account(s: Session, person: PersonRow, owes_me: bool) -> str:
    code = receivable_code(person.key) if owes_me else payable_code(person.key)
    acct = store.ensure_account(s, code, person.name if owes_me else f"I owe {person.name}")
    acct.person_id = person.id
    return code


# ---------------------------------------------------------------- questions and answers


@dataclass
class Question:
    kind: str  # "same?" | "name them"
    people: list[PersonRow]
    why: str


def _decided(s: Session, kind: str, a: str, b: str = "") -> bool:
    x, y = sorted((a, b)) if b else (a, "")
    return (
        s.scalar(
            select(PersonDecisionRow.id).where(
                PersonDecisionRow.kind == kind, PersonDecisionRow.a == x, PersonDecisionRow.b == y
            )
        )
        is not None
    )


def _decide(s: Session, kind: str, a: str, b: str = "") -> None:
    x, y = sorted((a, b)) if b else (a, "")
    if not _decided(s, kind, x, y):
        s.add(PersonDecisionRow(kind=kind, a=x, b=y))


def active_people(s: Session) -> list[PersonRow]:
    return list(s.scalars(select(PersonRow).where(PersonRow.merged_into_id.is_(None)).order_by(PersonRow.name)))


@per_generation
def questions(s: Session) -> list[Question]:
    qs: list[Question] = []
    # every answer already given, read once (not one query per pair of people)
    decided = {(d.kind, d.a, d.b) for d in s.scalars(select(PersonDecisionRow))}

    def _known(kind: str, a: str, b: str = "") -> bool:
        x, y = sorted((a, b)) if b else (a, "")
        return (kind, x, y) in decided

    sights = [sighting_of(t) for t in lending_rows(s)]
    people = active_people(s)
    for k in sorted(shared_keys(sights)):
        upis = {x.upi for x in sights if x.key.upper() == k and x.upi}
        ps = {p.id: p for u in upis if (p := resolve(s, "", u))}
        unnamed = [p for p in ps.values() if not _known("named", p.key)]
        if len(ps) > 1 and unnamed:
            qs.append(
                Question(
                    "name them", list(ps.values()), f'The bank shows {len(ps)} different people as "{k}". Who is who?'
                )
            )
    names: dict[int, set[str]] = defaultdict(set)
    for a in s.scalars(select(PersonAliasRow).where(PersonAliasRow.kind == "name")):
        names[a.person_id].add(a.value)
    # names that look alike, grouped: "Ritesh", "Ritesha" and "Ritesh S" are ONE question, not three pairs
    parent = {p.id: p.id for p in people}

    def root(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    linked: set[int] = set()
    for i, p in enumerate(people):
        for q in people[i + 1 :]:
            if _known("different", p.key, q.key):
                continue
            pn = names[p.id] | {p.name}
            qn = names[q.id] | {q.name}
            if any(similar(x, y) for x in pn for y in qn):
                parent[root(p.id)] = root(q.id)
                linked.update((p.id, q.id))
    groups: dict[int, list[PersonRow]] = defaultdict(list)
    for p in people:
        if p.id in linked:
            groups[root(p.id)].append(p)
    for members in sorted(groups.values(), key=lambda g: g[0].name.lower()):
        members.sort(key=lambda p: (-len(p.name), p.name.lower()))  # the most complete name first
        if len(members) == 2:
            why = f'"{members[0].name}" and "{members[1].name}" look alike. Same person?'
        else:
            why = f"{len(members)} names look alike: {', '.join(p.name for p in members)}. Same person?"
        qs.append(Question("same?", members, why))
    return qs


def rename(s: Session, key: str, name: str) -> None:
    p = s.scalar(select(PersonRow).where(PersonRow.key == key))
    if p is None or not name.strip():
        return
    p.name = " ".join(name.split())
    for code, label in ((receivable_code(p.key), p.name), (payable_code(p.key), f"I owe {p.name}")):
        if acct := store.get_account(s, code):
            acct.name = label
    _decide(s, "named", p.key)
    store.record_event(s, EventType.ALIAS_LINKED, f"person:{p.key}", {"named": p.name})


def mark_different(s: Session, a: str, b: str) -> None:
    _decide(s, "different", a, b)


def merge(s: Session, keep_key: str, drop_key: str) -> int:
    """Fold drop into keep: aliases, ledger lines (reversal + corrected entry), and the decision. Returns lines moved."""
    keep = s.scalar(select(PersonRow).where(PersonRow.key == keep_key))
    drop = s.scalar(select(PersonRow).where(PersonRow.key == drop_key))
    if keep is None or drop is None or keep.id == drop.id:
        return 0
    for a in s.scalars(select(PersonAliasRow).where(PersonAliasRow.person_id == drop.id)):
        a.person_id, a.confirmed = keep.id, True
    replace = {
        receivable_code(drop.key): person_account(s, keep, True),
        payable_code(drop.key): person_account(s, keep, False),
    }
    moved = 0
    live = store.live_entry_ids(s)
    for code in list(replace):
        acct = store.get_account(s, code)
        if acct is None:
            continue
        for (eid,) in s.execute(select(PostingRow.entry_id).where(PostingRow.account_id == acct.id).distinct()).all():
            if eid in live:
                store.repost_replacing(s, eid, replace, f"same person as {keep.name}")
                moved += 1
    drop.merged_into_id = keep.id
    _decide(s, "same", keep.key, drop.key)
    store.record_event(s, EventType.PERSON_MERGED, f"person:{keep.key}", {"merged": drop.key, "lines": str(moved)})
    s.flush()
    return moved


# ---------------------------------------------------------------- balances and who owes what


@dataclass
class PersonView:
    person: PersonRow
    owes_me: int  # paise; negative = they paid back more than the lending on record
    i_owe: int
    open_items: int
    upis: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    lines: list[tuple[date, str, int, str]] = field(default_factory=list)  # date, account, +/- paise, text


@per_generation
def views(s: Session) -> list[PersonView]:
    bal = store.account_balances(s)
    live = store.live_entry_ids(s)
    out: list[PersonView] = []
    for p in active_people(s):
        rcv, pay = receivable_code(p.key), payable_code(p.key)
        v = PersonView(
            p,
            bal.get(rcv, 0),
            -bal.get(pay, 0),
            len(
                list(
                    s.scalars(
                        select(ObligationRow.id).where(
                            ObligationRow.person_id == p.id, ObligationRow.status.in_(("open", "part_paid"))
                        )
                    )
                )
            ),
        )
        for a in s.scalars(
            select(PersonAliasRow).where(PersonAliasRow.person_id == p.id).order_by(PersonAliasRow.value)
        ):
            (v.upis if a.kind == "upi" else v.names).append(a.value)
        q = (
            select(EntryRow.id, EntryRow.date, EntryRow.description, PostingRow.amount_paise, LedgerAccountRow.code)
            .join(PostingRow, PostingRow.entry_id == EntryRow.id)
            .join(LedgerAccountRow, LedgerAccountRow.id == PostingRow.account_id)
            .where(LedgerAccountRow.code.in_((rcv, pay)))
            .order_by(EntryRow.date)
        )
        for eid, day, text, amt, code in s.execute(q).tuples():
            if eid in live:
                v.lines.append((day, "owes me" if code == rcv else "I owe", amt, text))
        if v.lines or v.owes_me or v.i_owe:
            out.append(v)
    return sorted(out, key=lambda v: -(abs(v.owes_me) + abs(v.i_owe)))


PAID_BACK_DAYS = 90  # a friend's extra payment, returned by me this soon after, was them lending it to me


def rebuild_obligations(s: Session) -> dict[str, int]:
    """Who owes what, from the ledger, as one running balance per person in both directions.

    Money to a person first clears what I owe them, and only the rest makes them owe me; money from a person
    first clears what they owe me, and only the rest makes me owe them. So when a friend pays first and I pay
    them back later, the later payment settles their payment instead of looking like a new loan. Whatever a
    payment opens beyond what the books recorded (more back than was lent) is kind "overpayment".
    """
    s.execute(delete(SettlementRow))
    s.execute(delete(ObligationRow))
    live = store.live_entry_ids(s)
    out = {"open": 0, "settled": 0, "repaid_more_than_recorded": 0}
    next_id = 1
    for p in active_people(s):
        rcv, pay = (store.get_account(s, c) for c in (receivable_code(p.key), payable_code(p.key)))
        ids = [a.id for a in (rcv, pay) if a is not None]
        if not ids:
            continue
        q = (
            select(EntryRow.id, EntryRow.date, PostingRow.amount_paise, PostingRow.account_id)
            .join(PostingRow, PostingRow.entry_id == EntryRow.id)
            .where(PostingRow.account_id.in_(ids))
            .order_by(EntryRow.date, EntryRow.id)
        )
        obs: list[Obligation] = []
        rows: dict[int, ObligationRow] = {}
        for eid, day, amt, acct in s.execute(q).tuples():
            if eid not in live or not amt:
                continue
            # amt > 0: money went to them (on either account); amt < 0: money came from them
            clears, opens = (
                (Direction.I_OWE, Direction.THEY_OWE_ME) if amt > 0 else (Direction.THEY_OWE_ME, Direction.I_OWE)
            )
            # an overpayment nobody returned within PAID_BACK_DAYS is a question (share? gift?), not a debt to clear
            fresh = [
                o for o in obs if o.kind is not ObligationKind.OVERPAYMENT or (day - o.opened_on).days <= PAID_BACK_DAYS
            ]
            r = apply_payment(fresh, p.key, abs(amt), clears)
            for al in r.allocations:
                s.add(
                    SettlementRow(obligation_id=rows[al.obligation_id].id, entry_id=eid, amount_paise=al.amount_paise)
                )
            if not r.overpayment_paise:
                continue
            natural = (acct == (rcv.id if rcv else -1)) == (opens is Direction.THEY_OWE_ME)  # lending, or borrowing
            kind = ObligationKind.LOAN if natural else ObligationKind.OVERPAYMENT
            if not natural:
                out["repaid_more_than_recorded"] += 1
            o = Obligation(next_id, p.key, opens, kind, r.overpayment_paise, day)
            next_id += 1
            obs.append(o)
            row = ObligationRow(
                person_id=p.id,
                direction=opens.value,
                kind=kind.value,
                amount_paise=r.overpayment_paise,
                opened_on=day,
                source_entry_id=eid,
            )
            s.add(row)
            s.flush()
            rows[o.id] = row
        for o in obs:
            rows[o.id].status = o.status.value
            out["open" if o.outstanding_paise else "settled"] += 1
    s.flush()
    return out
