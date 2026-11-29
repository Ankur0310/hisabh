"""Find a known merchant in a statement line, by its UPI handle or its name (the list: merchant_list).

The UPI handle is checked first: "blinkit@paytm" is Blinkit whatever the bank printed as the name. Names
are matched as whole words, longest first, so "AMAZON PRIME" wins over "AMAZON". Names that are too short
or too common to trust ("VI", "DHAN", "JIO") are found by their handle only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from pfos.tagging.merchant_list import MERCHANTS

HANDLE = re.compile(r"([A-Za-z0-9.\-_]{2,})@[A-Za-z]{2,}")


@dataclass(frozen=True)
class Merchant:
    name: str
    txn_type: str
    category: str | None


@lru_cache(maxsize=1)
def _index() -> tuple[dict[str, Merchant], dict[str, Merchant], re.Pattern[str]]:
    handles: dict[str, Merchant] = {}
    words: dict[str, Merchant] = {}
    for name, names, locs, txn_type, category in MERCHANTS:
        m = Merchant(name, txn_type, category)
        for loc in locs:
            handles[loc] = m
        for w in names:
            words[w] = m
    alts = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return handles, words, re.compile(rf"(?<![A-Z0-9])({alts})(?![A-Z0-9])")


def handle_merchant(local: str) -> Merchant | None:
    """'blinkit', 'UPI-blinkit', 'swiggy.stores' → the merchant, if the part before the @ is one we know."""
    handles = _index()[0]
    loc = local.lower().split("-")[-1]
    return handles.get(loc) or handles.get(loc.split(".")[0])


def find(text: str) -> Merchant | None:
    for local in HANDLE.findall(text or ""):
        m = handle_merchant(local)
        if m:
            return m
    _, words, rx = _index()
    hit = rx.search((text or "").upper())
    return words[hit.group(1)] if hit else None
