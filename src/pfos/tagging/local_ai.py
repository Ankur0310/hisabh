"""Setting up the local AI: find Ollama, use a model the owner already has, or download one.

Everything here talks to Ollama on this computer only (127.0.0.1), like `tagging.ai`. The state the
setup page shows is worked out fresh each time: is Ollama installed, is it running, which of its
models can sort transactions, which one is chosen, and whether a download is under way.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from pfos import settings_store
from pfos.tagging import ai, starter

KEY = "ai_model"
# Families that follow the tagging instructions well, best first. Anything else that chats still works.
PREFERRED = ("qwen2.5", "qwen3", "llama3.1", "llama3.2", "gemma3", "gemma2", "mistral", "phi4", "phi3", "llama3")
EMBEDDING_HINTS = ("embed", "bert", "minilm", "bge")
BIG = ("qwen2.5:7b", "4.7 GB", "best at sorting; needs 16 GB of memory or more")
SMALL = ("llama3.2:3b", "2 GB", "lighter, for computers with 8 GB of memory")

PULL: dict = {"state": "idle", "model": "", "done": 0, "total": 0, "status": "", "error": ""}
_pull_lock = threading.Lock()


@dataclass(frozen=True)
class Model:
    name: str
    size_gb: float
    params: str  # "7.6B", or "" when Ollama does not say
    family: str

    @property
    def label(self) -> str:
        bits = [x for x in (self.params and f"{self.params} parameters", f"{self.size_gb:.1f} GB") if x]
        return f"{self.name} ({', '.join(bits)})"


@dataclass
class Setup:
    state: str  # missing | stopped | empty | choose | pulling | ready
    chosen: str
    models: list[Model] = field(default_factory=list)  # the ones that can sort transactions
    others: list[str] = field(default_factory=list)  # installed but not for this (embedding models)
    best: str = ""
    recommended: tuple[str, str, str] = BIG
    alternative: tuple[str, str, str] = SMALL
    memory_gb: float | None = None
    pull: dict = field(default_factory=dict)
    note: str = ""  # what was decided for the owner, e.g. a model chosen automatically
    embed: str = ""  # an embedding model for "like your past answers", if one is downloaded
    error: str = ""

    @property
    def ready(self) -> bool:
        return self.state == "ready"


def installed() -> bool:
    if shutil.which("ollama"):
        return True
    return any(p.exists() for p in (Path("/Applications/Ollama.app"), Path.home() / "Applications/Ollama.app"))


def memory_gb() -> float | None:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (ValueError, OSError, AttributeError):
        return None


def _usable(raw: list[dict]) -> tuple[list[Model], list[str]]:
    good, other = [], []
    for m in raw:
        name = m.get("name") or m.get("model") or ""
        d = m.get("details") or {}
        fams = " ".join([d.get("family") or "", *(d.get("families") or [])]).lower()
        if any(h in name.lower() or h in fams for h in EMBEDDING_HINTS):
            other.append(name)
            continue
        good.append(Model(name, (m.get("size") or 0) / 1e9, d.get("parameter_size") or "", d.get("family") or ""))
    return good, other


def _rank(m: Model) -> tuple[int, float]:
    base = m.name.split(":", 1)[0].lower()
    pos = next((i for i, p in enumerate(PREFERRED) if base == p or base.startswith(p)), len(PREFERRED))
    return pos, -m.size_gb


def best_of(models: list[Model]) -> str:
    return min(models, key=_rank).name if models else ""


def _has(models: list[Model], want: str) -> bool:
    return any(m.name == want or (":" not in want and m.name.split(":", 1)[0] == want) for m in models)


def state(auto: bool = True) -> Setup:
    """What the setup page shows. With auto=True, a chosen model that is not downloaded is replaced by the
    best one already there (and said so), so a person who has Ollama with other models needs no download."""
    mem = memory_gb()
    rec, alt = (SMALL, BIG) if mem is not None and mem < 12 else (BIG, SMALL)
    chosen = settings_store.get(KEY, "") or ""
    out = Setup("missing", chosen or ai.DEFAULT_MODEL, recommended=rec, alternative=alt, memory_gb=mem, pull=dict(PULL))
    if PULL["state"] == "running":
        out.state = "pulling"
        return out
    try:
        raw = ai._call("/api/tags", timeout=4).get("models", [])
    except ai.AIUnavailable as e:
        out.state, out.error = ("stopped" if installed() else "missing"), str(e)
        return out
    out.models, out.others = _usable(raw)
    from pfos.tagging.similar import EMBED_MODELS

    out.embed = next((n for want in EMBED_MODELS for n in out.others if n == want or n.split(":", 1)[0] == want), "")
    out.best = best_of(out.models)
    if not out.models:
        out.state = "empty"
        return out
    if _has(out.models, out.chosen):
        out.state = "ready"
    elif auto:
        out.note = f"{out.chosen} isn't downloaded, so the app uses {out.best}, which you already have."
        choose(out.best)
        out.chosen, out.state = out.best, "ready"
    else:
        out.state = "choose"
    return out


def choose(name: str) -> None:
    settings_store.set(KEY, name)


# ---------------------------------------------------------------- downloading a model
def start_pull(name: str, chat: bool = True) -> bool:
    """Download a model in the background; progress is in PULL. False if one is already running.
    chat=False for the embedding model: it is not the one that sorts, so the choice stays as it is."""
    with _pull_lock:
        if PULL["state"] == "running":
            return False
        PULL.update(state="running", model=name, done=0, total=0, status="Starting", error="", started=time.time())
    threading.Thread(target=_pull, args=(name, chat), daemon=True).start()
    return True


def _pull(name: str, chat: bool = True) -> None:
    url = ai.HOST + "/api/pull"
    try:
        ai._assert_local(url)
        req = urllib.request.Request(
            url, data=json.dumps({"name": name, "stream": True}).encode(), headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=60 * 60) as r:
            for line in r:
                if not line.strip():
                    continue
                msg = json.loads(line)
                if msg.get("error"):
                    raise RuntimeError(msg["error"])
                PULL["status"] = msg.get("status", "")
                if msg.get("total"):
                    PULL["total"], PULL["done"] = msg["total"], msg.get("completed", 0)
        if chat:
            choose(name)
        PULL.update(state="done", status="Downloaded")
    except Exception as e:  # noqa: BLE001 — shown on the page, never lost
        PULL.update(state="error", error=f"The download stopped: {e}")


# ---------------------------------------------------------------- trying it
SAMPLE = [
    {"id": "1", "amount": 640, "text": "UPI/DR/61000005/SWIGGY/ICIC/upiswiggy", "count": 1},
    {"id": "2", "amount": 1840, "text": "BBPS BESCOM ELECTRICITY BILL", "count": 1},
    {"id": "3", "amount": 412, "text": "POS 4521XXXX1234 SHREE GANESH MEDICOS PUNE", "count": 1},
]


def menu() -> list[tuple[str, str, str]]:
    """The spending keys the AI picks from, without needing the database (for trying a model)."""
    from pfos.parakh.taxonomy import KEYS
    from pfos.tagging.engine import NOT_ANSWERS, NOT_FOR_AI

    return [
        (k.key, k.label, k.about)
        for k in KEYS
        if k.key.split(".")[0] not in NOT_FOR_AI
        and k.key not in NOT_ANSWERS
        and k.txn_type in ("expense", "fee", "investment")
    ]


def try_it(expense: list[str], income: list[str]) -> dict:
    """Sort three invented lines with the chosen model. Returns what it said and how long it took."""
    from pfos.parakh.taxonomy import BY_KEY, key_for

    t0 = time.time()
    keys = menu()
    known = {k for k, _l, _a in keys}
    examples = []
    for e in starter.examples(set(expense) | set(income)):
        cat = (e.get("category") or "").split("›")[-1].strip() or None
        k = key_for(e["type"], cat)
        if e["dir"] == "out" and k in known:
            examples.append(dict(text=e["text"], amount=e["amount"], key=k, common=True))
    try:
        out = ai.classify(SAMPLE, keys, examples[:20])
    except ai.AIUnavailable as e:
        return {"ok": False, "error": str(e), "seconds": round(time.time() - t0, 1)}
    by_id = {str(r.get("id")): r for r in out if isinstance(r, dict)}
    rows = []
    for item in SAMPLE:
        got: dict = by_id.get(str(item["id"])) or {}
        first = (got.get("keys") or [{}])[0] if isinstance(got.get("keys"), list) else {}
        k = str(first.get("key", "")) if isinstance(first, dict) else ""
        rows.append({"text": str(item["text"]), "answer": BY_KEY[k].label if k in BY_KEY else "no answer"})
    return {"ok": bool(by_id), "rows": rows, "seconds": round(time.time() - t0, 1), "model": ai.model()}
