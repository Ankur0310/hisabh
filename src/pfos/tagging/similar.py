"""Nearest match: a payee with no rule of its own, whose line reads like ones you already answered, gets
the answer you gave those, before the local AI is asked (and much faster).

How alike two lines are is measured with vectors:
- nomic-embed-text (or another embedding model) through Ollama when one is downloaded: it knows that
  "MEDICOS" and "PHARMACY" are alike;
- otherwise letter trigrams worked out here, which still catch the same shop printed a little differently.

Spending only: whether money coming in is salary, an investment payout or a friend repaying depends on who
sent it, not on how the line reads (on real data every such guess was wrong). A suggestion needs a close
best match AND at least two close past answers agreeing. Your past answers about people are not used.
"""

from __future__ import annotations

import math
import re
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select

from pfos.db.models import Category, Transaction
from pfos.tagging import ai

EMBED_MODELS = ("nomic-embed-text", "mxbai-embed-large", "bge-m3", "snowflake-arctic-embed", "all-minilm")
DOWNLOAD = ("nomic-embed-text", "270 MB")
K = 5
# how alike the nearest known shop must be for its shop type to be passed to the local AI as a hint
HINT_MIN = {"embed": 0.6, "letters": 0.5}
# best similarity needed, how alike counts as "close", share of close matches that must agree.
# Letters can't tell "KRISHNA SWEETS" from "KRISHNA MOTORS" (0.53, as alike as a real match), so without an
# embedding model only near-identical spellings count. The embedding limits come from tools/dev/ai_eval.py.
LIMITS = {"embed": (0.88, 0.8, 0.6), "letters": (0.75, 0.65, 0.6)}
SURE_SHARE = 0.8
MIN_AGREE = 2
NO_SUGGEST = {"lent", "lent_repayment", "borrowed", "borrowed_repayment", "transfer"}
_WORD = re.compile(r"[A-Za-z]{3,}")
# words that say nothing about the shop: payment apps, banks, statement codes
NOISE = {
    "UPI",
    "NEFT",
    "IMPS",
    "RTGS",
    "POS",
    "ECOM",
    "TRANSFER",
    "PAYMENT",
    "PAY",
    "SENT",
    "RECEIVED",
    "THE",
    "INDIA",
    "BANK",
    "LTD",
    "LIMITED",
    "PVT",
    "PRIVATE",
    "SBIN",
    "HDFC",
    "ICIC",
    "UTIB",
    "YESB",
    "KKBK",
    "IDFB",
    "BARB",
    "PUNB",
    "CNRB",
    "PAYTM",
    "PAYTMQR",
    "BHARATPE",
    "FBPE",
    "YBL",
    "IBL",
    "AXL",
    "APL",
    "OKICICI",
    "OKSBI",
    "OKHDFCBANK",
    "OKAXIS",
    "ICICI",
    "HDFCBANK",
    "AXISBANK",
    "YESBANK",
    "SBI",
    "PHONEPE",
    "GPAY",
    "RAZORPAY",
    "PAYU",
    "BILLDESK",
    "CASHFREE",
    "COLLECT",
    "REQUEST",
    "MANDATE",
}


def clean(text: str) -> str:
    """The words that name the payee: 'UPI/DR/6123/SRI SAI TEA STALL/YESB/paytmqr28@paytm/UPI' → 'SRI SAI TEA STALL'."""
    out: list[str] = []
    for w in _WORD.findall(text or ""):
        u = w.upper()
        if u not in NOISE and not u.startswith("PAYTMQR") and set(u) != {"X"} and u not in out:
            out.append(u)
    return " ".join(out)


@dataclass
class Answer:
    key: str
    name: str
    text: str
    direction: str
    txn_type: str
    cat_id: int | None
    shop_type: str = ""  # for entries of the merchant database
    source: str = "mine"  # "mine" (your answer) or "merchant" (merchants/)


@dataclass
class Suggestion:
    txn_type: str
    cat_id: int | None
    conf: float
    sure: bool
    like: list[str] = field(default_factory=list)  # names of the past payees it resembles
    like_shops: list[str] = field(default_factory=list)  # names of known shops (merchants/) it resembles

    @property
    def why(self) -> str:
        """'Like your answers for New Balaji Medical, and known shops: Medplus, Apollo'"""
        parts = []
        if self.like:
            parts.append(f"your answer{'s' if len(self.like) > 1 else ''} for {', '.join(self.like)}")
        if self.like_shops:
            parts.append(f"known shop{'s' if len(self.like_shops) > 1 else ''}: {', '.join(self.like_shops)}")
        return "Like " + ", and ".join(parts)


# ---------------------------------------------------------------- vectors
def _trigrams(text: str) -> dict[str, float]:
    t = f"  {text} "
    c = Counter(t[i : i + 3] for i in range(len(t) - 2))
    n = math.sqrt(sum(v * v for v in c.values())) or 1.0
    return {g: v / n for g, v in c.items()}


def _dot_sparse(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(g, 0.0) for g, v in a.items())


def embed_model() -> str:
    """An embedding model already in Ollama, or '' (then letter trigrams are used)."""
    try:
        names = [m.get("name") or m.get("model") or "" for m in ai._call("/api/tags", timeout=4).get("models", [])]
    except ai.AIUnavailable:
        return ""
    for want in EMBED_MODELS:
        for n in names:
            if n == want or n.split(":", 1)[0] == want:
                return n
    return ""


_CACHE: dict[tuple[str, str], list[float]] = {}


def _saved(model: str, texts: list[str]) -> int:
    """Vectors saved by earlier runs (table embeddings) into the memory cache. Returns how many were found."""
    from pfos.db.models import EmbeddingRow
    from pfos.db.session import session_scope

    found = 0
    try:
        with session_scope() as s:
            for i in range(0, len(texts), 500):
                q = select(EmbeddingRow).where(EmbeddingRow.model == model, EmbeddingRow.text.in_(texts[i : i + 500]))
                for r in s.scalars(q):
                    _CACHE[(model, r.text)] = array("f", r.vector).tolist()
                    found += 1
    except Exception:  # noqa: BLE001 — no database (a tool run): work everything out again
        return 0
    return found


def _save(model: str, vecs: dict[str, list[float]]) -> None:
    from pfos.db.models import EmbeddingRow
    from pfos.db.session import session_scope

    try:
        with session_scope() as s:
            for t, v in vecs.items():
                s.merge(EmbeddingRow(model=model, text=t, vector=array("f", v).tobytes()))
    except Exception:  # noqa: BLE001 — saving is only a speed-up
        pass


def _embed(model: str, texts: list[str]) -> list[list[float]]:
    """Vectors for these texts: from memory, else saved by an earlier run, else worked out now (and saved)."""
    texts = [t[:200] for t in texts]
    todo = [t for t in dict.fromkeys(texts) if (model, t) not in _CACHE]
    if todo and _saved(model, todo):
        todo = [t for t in todo if (model, t) not in _CACHE]
    new: dict[str, list[float]] = {}
    for i in range(0, len(todo), 64):
        chunk = todo[i : i + 64]
        out = ai._call("/api/embed", {"model": model, "input": [f"classification: {t}" for t in chunk]}, timeout=120)
        for t, v in zip(chunk, out.get("embeddings") or []):
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            _CACHE[(model, t)] = new[t] = [x / n for x in v]
    if new:
        _save(model, new)
    return [_CACHE.get((model, t), []) for t in texts]


class Index:
    """Your past answers, one per payee and direction, ready to compare a new line against."""

    def __init__(self, answers: list[Answer], model: str = ""):
        self.answers = [a for a in answers if clean(a.text)]
        self.model = model
        self.kind = "embed" if model else "letters"
        self._vec: list = []
        if model:
            try:
                self._vec = _embed(model, [clean(a.text) for a in self.answers])
            except ai.AIUnavailable:
                self.model, self.kind = "", "letters"
        if not self.model:
            self._vec = [_trigrams(clean(a.text)) for a in self.answers]

    def _vector(self, text: str):
        if self.model:
            return _embed(self.model, [clean(text)])[0]
        return _trigrams(clean(text))

    def nearest(
        self, text: str, direction: str, key: str = "", k: int = K, source: str = ""
    ) -> list[tuple[float, Answer]]:
        if not clean(text):
            return []
        q = self._vector(text)
        scored = []
        for a, v in zip(self.answers, self._vec):
            if a.direction != direction or (key and a.key == key) or not v or (source and a.source != source):
                continue
            sim = sum(x * y for x, y in zip(q, v)) if self.model else _dot_sparse(q, v)
            scored.append((sim, a))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]

    def hint(self, text: str) -> str:
        """The shop type of the nearest known shop, if it is near enough: 'pharmacy chain'. For the local AI."""
        near = self.nearest(text, "out", k=1, source="merchant")
        return near[0][1].shop_type if near and near[0][0] >= HINT_MIN[self.kind] else ""

    def suggest(
        self, text: str, direction: str, key: str = "", limits: tuple[float, float, float] | None = None
    ) -> Suggestion | None:
        best_min, close, share_min = limits or LIMITS[self.kind]
        if direction != "out":
            return None
        near = self.nearest(text, direction, key)
        if not near or near[0][0] < best_min:
            return None
        votes: dict[tuple[str, int | None], float] = defaultdict(float)
        names: dict[tuple[str, int | None], list[Answer]] = defaultdict(list)
        for sim, a in near:
            if sim < close:
                break
            votes[(a.txn_type, a.cat_id)] += sim
            names[(a.txn_type, a.cat_id)].append(a)
        (txn_type, cat_id), w = max(votes.items(), key=lambda kv: kv[1])
        share = w / sum(votes.values())
        agree = names[(txn_type, cat_id)]
        if share < share_min or txn_type != "expense" or len(agree) < MIN_AGREE:
            return None
        top = near[0][0]
        sure = share >= SURE_SHARE
        conf = round(min(0.97, share * (0.85 + 0.15 * (top - best_min) / (1 - best_min))), 2)
        mine = [a.name for a in agree if a.source == "mine"][:3]
        shops = [a.name for a in agree if a.source == "merchant"][: 3 - min(len(mine), 2)]
        return Suggestion(txn_type, cat_id, conf, sure, mine, shops)


def answers(s) -> list[Answer]:
    """What you decided yourself (edits, Review choices, approved answers): one per payee and direction.
    Not people, not loans or transfers, and not 'UPI Payment' (which says nothing about the payee)."""
    upi = {c.id for c in s.scalars(select(Category).where(Category.name.in_(("UPI Payment",))))}
    q = (
        select(Transaction)
        .where(
            Transaction.tag_source.in_(("manual", "owner", "learned_rule")),
            Transaction.txn_type != "unclassified",
            Transaction.transfer_group_id.is_(None),
        )
        .order_by(Transaction.date.desc())
    )
    out, seen = [], set()
    for t in s.scalars(q):
        k = (t.counterparty_key or t.raw_narration[:40], t.direction)
        if k in seen:
            continue
        seen.add(k)
        if t.counterparty_kind == "person" or t.txn_type != "expense" or t.category_id in upi or t.splits:
            continue
        out.append(
            Answer(k[0], t.counterparty_name or k[0], t.raw_narration or "", t.direction, t.txn_type, t.category_id)
        )
        if len(out) >= 5000:
            break
    return out


def merchant_answers(s) -> list[Answer]:
    """The merchant database as answers anyone would give, described by shop type: 'MEDPLUS pharmacy' is
    Health. So a new install, with no answers of its own yet, still finds "KRISHNA PHARMACY" a pharmacy.
    Spending categories only."""
    from pfos.parakh.categories import ids_by_name
    from pfos.parakh.merchant_db import read_entries
    from pfos.parakh.taxonomy import BY_KEY

    cats = ids_by_name(s)
    out = []
    for e in read_entries():
        k = BY_KEY[e["category"]]
        cid = cats.get(k.category) if k.category else None
        if k.txn_type != "expense" or cid is None:
            continue
        name = (e["aliases"] or [e["name"]])[0]
        out.append(
            Answer(f"merchant:{e['id']}", e["name"], f"{name} {e['shop_type']}", "out", "expense", cid,
                   e["shop_type"], "merchant")
        )  # fmt: skip
    return out
