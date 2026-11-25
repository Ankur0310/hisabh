"""People and their aliases: one friend, many names on statements.

Banks show the same person as a UPI id, a phone-number UPI id, or a cut-off name
("ABHA", "ABHAY G"). Every alias points to one Person. A new name is scored against known
people; only a confident match is linked automatically, the rest are asked once.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum


class AliasKind(str, Enum):
    UPI = "upi"
    PHONE = "phone"
    NAME = "name"


def normalize(kind: AliasKind, value: str) -> str:
    v = value.strip().lower()
    if kind is AliasKind.PHONE:
        digits = re.sub(r"\D", "", v)
        return digits[-10:]
    if kind is AliasKind.NAME:
        return re.sub(r"[^a-z]", "", v)
    return v


@dataclass(frozen=True)
class Alias:
    kind: AliasKind
    value: str
    confirmed: bool = True

    @property
    def key(self) -> str:
        return normalize(self.kind, self.value)


@dataclass
class Person:
    key: str  # stable id used in account codes, e.g. "abhay"
    name: str
    aliases: list[Alias] = field(default_factory=list)

    def add_alias(self, alias: Alias) -> None:
        if all((a.kind, a.key) != (alias.kind, alias.key) for a in self.aliases):
            self.aliases.append(alias)


@dataclass(frozen=True)
class Match:
    person_key: str
    score: float  # 0..1
    reason: str


AUTO_LINK = 0.95  # at or above: link without asking
ASK = 0.6  # between ASK and AUTO_LINK: ask once on the Train page


def _name_score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 0.9
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 4 and long_.startswith(short):
        return 0.8  # bank cut the name short: ABHA -> ABHAY, ABHAYG -> ABHAYGUPTA
    return 0.7 * SequenceMatcher(None, a, b).ratio()


def match_person(seen: Alias, people: Sequence[Person]) -> Match | None:
    """Best known person for a name seen on a statement, or None if nobody is close."""
    best: Match | None = None
    key = seen.key
    for p in people:
        for a in p.aliases:
            if a.kind is seen.kind and a.key == key and seen.kind in (AliasKind.UPI, AliasKind.PHONE):
                score, why = (1.0, "same UPI id") if seen.kind is AliasKind.UPI else (0.97, "same phone number")
            elif a.kind is AliasKind.NAME and seen.kind is AliasKind.NAME:
                score, why = _name_score(key, a.key), "similar name"
            else:
                continue
            if best is None or score > best.score:
                best = Match(p.key, score, why)
    return best if best and best.score >= ASK else None


def merge(keep: Person, drop: Person) -> Person:
    """Fold drop's aliases into keep (the caller moves balances and obligations)."""
    for a in drop.aliases:
        keep.add_alias(a)
    return keep
