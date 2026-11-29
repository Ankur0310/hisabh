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
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select

from pfos.db.models import Category, Transaction
from pfos.tagging import ai

EMBED_MODELS = ("nomic-embed-text", "mxbai-embed-large", "bge-m3", "snowflake-arctic-embed", "all-minilm")
DOWNLOAD = ("nomic-embed-text", "270 MB")
K = 5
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


@dataclass
class Suggestion:
    txn_type: str
    cat_id: int | None
    conf: float
    sure: bool
    like: list[str] = field(default_factory=list)  # names of the past payees it resembles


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


def _embed(model: str, texts: list[str]) -> list[list[float]]:
    todo = [t for t in dict.fromkeys(texts) if (model, t) not in _CACHE]
    for i in range(0, len(todo), 64):
        chunk = todo[i : i + 64]
        out = ai._call("/api/embed", {"model": model, "input": [f"classification: {t}" for t in chunk]}, timeout=120)
        for t, v in zip(chunk, out.get("embeddings") or []):
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            _CACHE[(model, t)] = [x / n for x in v]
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

    def nearest(self, text: str, direction: str, key: str = "", k: int = K) -> list[tuple[float, Answer]]:
        if not clean(text):
            return []
        q = self._vector(text)
        scored = []
        for a, v in zip(self.answers, self._vec):
            if a.direction != direction or (key and a.key == key) or not v:
                continue
            sim = sum(x * y for x, y in zip(q, v)) if self.model else _dot_sparse(q, v)
            scored.append((sim, a))
        scored.sort(key=lambda x: -x[0])
        return scored[:k]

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
        names: dict[tuple[str, int | None], list[str]] = defaultdict(list)
        for sim, a in near:
            if sim < close:
                break
            votes[(a.txn_type, a.cat_id)] += sim
            names[(a.txn_type, a.cat_id)].append(a.name)
        (txn_type, cat_id), w = max(votes.items(), key=lambda kv: kv[1])
        share = w / sum(votes.values())
        agree = names[(txn_type, cat_id)]
        if share < share_min or txn_type != "expense" or len(agree) < MIN_AGREE:
            return None
        top = near[0][0]
        sure = share >= SURE_SHARE
        conf = round(min(0.97, share * (0.85 + 0.15 * (top - best_min) / (1 - best_min))), 2)
        return Suggestion(txn_type, cat_id, conf, sure, agree[:3])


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
