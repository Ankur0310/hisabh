"""The merchant database: the public merchants/ directory of the repo, read into memory on first use.

Nothing here calls a server. The files arrive with the code (hisabh update); a file that changes on disk is
read again on the next lookup (its size and time are checked, not its contents). Lookups are dictionary
reads, so the list can grow to tens of thousands of merchants without slowing an import down.

Names are matched as whole words, longest first ("AMAZON PRIME" before "AMAZON"), and spaces don't matter
("BIG BASKET" finds BIGBASKET). A merchant with no names is found by its UPI handle only.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from pfos.parakh.taxonomy import BY_KEY

NOT_MERCHANTS = ("schema.json", "gateways.json")
JOIN_MIN = 6  # "BIG BASKET" may match BIGBASKET; shorter joins are too likely to be chance
_WORD = re.compile(r"[A-Z0-9]+")


@dataclass(frozen=True)
class Merchant:
    id: str
    name: str
    key: str  # taxonomy key: groceries.quick_commerce
    txn_type: str  # from the key: expense / investment ...
    category: str | None  # hisabh category name for the key (the shim), None for transfers and investments
    shop_type: str
    status: str  # confirmed / suggested

    @property
    def confirmed(self) -> bool:
        return self.status == "confirmed"


@dataclass(frozen=True)
class Hit:
    merchant: Merchant
    by: str  # "handle" or "name"
    words: str  # what matched: the handle, or the name as printed


_FOLDERS: dict[str, Path] = {}


def folder() -> Path:
    """PFOS_MERCHANTS_DIR, else the copy inside an installed package, else merchants/ in the repo."""
    env = os.environ.get("PFOS_MERCHANTS_DIR", "")
    if env not in _FOLDERS:  # worked out once (a page can look a few hundred merchants up)
        if env:
            _FOLDERS[env] = Path(env)
        else:
            here = Path(__file__).resolve()
            packaged = here.parents[1] / "_merchants"
            _FOLDERS[env] = packaged if packaged.is_dir() else here.parents[3] / "merchants"
    return _FOLDERS[env]


def words(text: str) -> list[str]:
    """'Domino's Pizza, BLR-1' -> ['DOMINOS', 'PIZZA', 'BLR', '1']."""
    return _WORD.findall((text or "").upper().replace("'", ""))


def merchant_files(where: Path | None = None) -> list[Path]:
    return sorted(p for p in (where or folder()).glob("*.json") if p.name not in NOT_MERCHANTS)


def read_entries(where: Path | None = None) -> list[dict]:
    out = []
    for p in merchant_files(where):
        for e in json.loads(p.read_text(encoding="utf-8"))["merchants"]:
            out.append({**e, "_file": p.name})
    return out


class Index:
    def __init__(self, entries: list[dict]):
        self.handles: dict[str, Merchant] = {}
        self.names: dict[tuple[str, ...], Merchant] = {}
        self.joined: dict[str, Merchant] = {}
        self.size = 0
        for e in entries:
            k = BY_KEY[e["category"]]
            m = Merchant(e["id"], e["name"], k.key, k.txn_type, k.category, e["shop_type"], e["status"])
            self.size += 1
            for h in e["handles"]:
                self.handles[h.lower()] = m
            for a in e["aliases"]:
                w = tuple(words(a))
                self.names[w] = m
                if len("".join(w)) >= JOIN_MIN:
                    self.joined.setdefault("".join(w), m)
        self.longest = max((len(w) for w in self.names), default=1)

    def by_handle(self, local: str) -> Merchant | None:
        """'blinkit', 'UPI-blinkit', 'swiggy.stores' -> the merchant, if the part before the @ is known."""
        loc = local.lower().split("-")[-1]
        return self.handles.get(loc) or self.handles.get(loc.split(".")[0])

    def by_name(self, text: str) -> tuple[Merchant, str] | None:
        """The longest known name in the text, as whole words; the leftmost when two are as long."""
        ws = words(text)
        best: tuple[int, int, Merchant, str] | None = None
        for i in range(len(ws)):
            for n in range(min(self.longest + 2, len(ws) - i), 0, -1):
                part = ws[i : i + n]
                m = self.names.get(tuple(part)) or self.joined.get("".join(part))
                if m:
                    size = len("".join(part))
                    if best is None or size > best[0]:
                        best = (size, i, m, " ".join(part))
                    break
        return (best[2], best[3]) if best else None


_cache: dict[str, object] = {}


def index() -> Index:
    """The loaded list; read again when a file in the folder changed (looked at most once a second)."""
    where = folder()
    now = time.monotonic()
    if _cache.get("where") == str(where) and now - float(_cache.get("checked", 0.0)) < 1.0:  # type: ignore[arg-type]
        return _cache["index"]  # type: ignore[return-value]
    _cache["where"], _cache["checked"] = str(where), now
    files = merchant_files(where)
    stamp = tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in files)
    if _cache.get("stamp") != (str(where), stamp):
        _cache["index"] = Index(read_entries(where))
        _cache["stamp"] = (str(where), stamp)
    return _cache["index"]  # type: ignore[return-value]


def gateways() -> list[str]:
    """Every gateway name as printed (RAZORPAY, RZP, PAYU ...)."""
    p = folder() / "gateways.json"
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"gateways": []}
    return [a for g in data["gateways"] for a in g["aliases"]]
