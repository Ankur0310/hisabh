"""Find a known merchant in a statement line, by its UPI handle or its name (the list: merchants/ in the repo,
read by pfos.parakh.merchant_db).

The UPI handle is checked first: "blinkit@paytm" is Blinkit whatever the bank printed as the name. Names are
matched as whole words, longest first, so "AMAZON PRIME" wins over "AMAZON". Names that are too short or too
common to trust ("VI", "DHAN", "JIO") are found by their handle only.
"""

from __future__ import annotations

import re

from pfos.parakh.merchant_db import Hit, Merchant, index

HANDLE = re.compile(r"([A-Za-z0-9.\-_]{2,})@[A-Za-z]{2,}")

__all__ = ["HANDLE", "Hit", "Merchant", "find", "find_hit", "handle_merchant"]


def handle_merchant(local: str) -> Merchant | None:
    return index().by_handle(local)


def find_hit(text: str) -> Hit | None:
    ix = index()
    for local in HANDLE.findall(text or ""):
        m = ix.by_handle(local)
        if m:
            return Hit(m, "handle", local.lower())
    got = ix.by_name(text or "")
    return Hit(got[0], "name", got[1]) if got else None


def find(text: str) -> Merchant | None:
    hit = find_hit(text)
    return hit.merchant if hit else None
