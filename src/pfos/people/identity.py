"""Who is who, from statement lines alone (pure logic, no database).

A sighting is one statement line's view of a person: the payee key (letters of the name as the bank
printed it), and, where the bank shows it, the start of their UPI id.

Rules:
- Lines with the same UPI id are the same person, whatever the name spelling.
- A name key seen with ONE UPI id (or none) belongs to that person.
- A name key seen with TWO OR MORE different UPI ids is shared by different people (e.g. two friends
  both shown as "NEHA S"): each UPI id becomes its own person, and the bare name decides nothing.
- Similar names with no shared UPI id are never joined automatically; they become a question.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher


@dataclass(frozen=True)
class Sighting:
    key: str  # payee key, e.g. "NEHAS"
    upi: str  # start of the UPI id as printed (lower case), "" if the bank does not show it
    name: str  # payee name as printed, e.g. "Neha S"


def upi_node(upi: str) -> str:
    return f"upi:{upi.lower()}"


def key_node(key: str) -> str:
    return f"key:{key.upper()}"


@dataclass
class Cluster:
    nodes: set[str] = field(default_factory=set)
    names: Counter[str] = field(default_factory=Counter)

    @property
    def name(self) -> str:
        return self.names.most_common(1)[0][0] if self.names else "Unknown"

    @property
    def keys(self) -> set[str]:
        return {n[4:] for n in self.nodes if n.startswith("key:")}

    @property
    def upis(self) -> set[str]:
        return {n[4:] for n in self.nodes if n.startswith("upi:")}


class _Union:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def shared_keys(sightings: Iterable[Sighting]) -> set[str]:
    """Name keys printed with two or more different UPI ids: they stand for more than one person."""
    upis: dict[str, set[str]] = defaultdict(set)
    for s in sightings:
        if s.upi:
            upis[s.key.upper()].add(s.upi.lower())
    return {k for k, v in upis.items() if len(v) >= 2}


def cluster(sightings: Iterable[Sighting]) -> list[Cluster]:
    """Group sightings into people. Shared name keys are kept out of every cluster (see shared_keys)."""
    seen = list(sightings)
    shared = shared_keys(seen)
    u = _Union()
    for s in seen:
        k = s.key.upper()
        if s.upi:
            u.find(upi_node(s.upi))
            if k not in shared:
                u.union(upi_node(s.upi), key_node(k))
        elif k not in shared:
            u.find(key_node(k))
    groups: dict[str, Cluster] = {}
    for s in seen:
        node = upi_node(s.upi) if s.upi else key_node(s.key)
        if not s.upi and s.key.upper() in shared:
            continue  # a shared name without a UPI id: cannot tell which person
        root = u.find(node)
        c = groups.setdefault(root, Cluster())
        c.nodes.add(node)
        if s.key.upper() not in shared:
            c.nodes.add(key_node(s.key))
        c.names[s.name] += 1
    return list(groups.values())


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def similar(a: str, b: str) -> bool:
    """Names that could be one person cut short by different banks: 'ABHA' / 'ABHAY G', 'RAHUL K' / 'RAHUL KUMAR'."""
    x, y = _letters(a), _letters(b)
    if not x or not y or x == y:
        return bool(x) and x == y
    short, long_ = sorted((x, y), key=len)
    if len(short) >= 4 and long_.startswith(short):
        return True
    return SequenceMatcher(None, x, y).ratio() >= 0.85
