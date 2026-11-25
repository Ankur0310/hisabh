"""Background AI tagging job (D43): one question per payee, applied to all its transactions."""

import re
import threading
import time
from collections import defaultdict

from sqlalchemy import or_, select

from pfos import settings_store
from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.tagging import ai
from pfos.tagging.learned import LENDING, PERSON_REVIEW_PAISE, PROTECTED, fill_counterparty

BATCH = 15
OUT_OK = {"expense", "fee", "transfer", "investment", "lent", "borrowed_repayment", "emi_adjustment"}
IN_OK = {"income", "refund", "transfer", "investment_withdrawal", "lent_repayment", "borrowed"}
DEFAULT_NOTES = (
    "Rule: UPI payment (default)",
    "Rule: Card purchase (default)",
    "Rule: No rule matched",
    "Rule: Card refund (choose category)",
)

_lock = threading.Lock()
STATUS = {
    "state": "idle",
    "groups": 0,
    "done": 0,
    "applied": 0,
    "suggested": 0,
    "error": "",
    "started": None,
    "finished": None,
    "model": "",
}


def threshold() -> float:
    try:
        return float(settings_store.get("ai_threshold", "0.85"))
    except ValueError:
        return 0.85


def _candidates(s, recheck: bool = False):
    q = select(Transaction).where(
        Transaction.transfer_group_id.is_(None),
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.notin_(PROTECTED + ("learned_rule",))),
        Transaction.review_status != "reviewed",
    )
    if recheck:  # D69: Train page asks the AI again about everything you haven't decided (AI + default + rules)
        q = q.where(
            or_(Transaction.tag_source.is_(None), Transaction.tag_source.in_(("none", "ai", "builtin_rule"))),
            or_(Transaction.note.is_(None), Transaction.note != "Rule: Small spends (UPI under limit)"),
        )
    else:
        q = q.where(or_(Transaction.txn_type == "unclassified", Transaction.note.in_(DEFAULT_NOTES)))
    groups, rows = defaultdict(list), defaultdict(list)
    for t in s.scalars(q):
        if t.splits:
            continue
        fill_counterparty(t)
        k = (t.counterparty_key or f"id{t.id}", t.direction)
        groups[k].append(t.id)
        rows[k].append(t)
    # D46: small UPI payments to people already filed as "UPI Payment" — the AI can't add much there.
    # D74: except on Train's "Re-check everything", where you want a real category for every card.
    for k in list(groups) if not recheck else []:
        rs = rows[k]
        if all(
            r.counterparty_kind == "person" and r.review_status == "auto_ok" and r.note == "Rule: UPI payment (default)"
            for r in rs
        ):
            del groups[k]
    return groups


def pending_groups() -> int:
    with session_scope() as s:
        return len(_candidates(s))


def _cat_maps(s):
    cats = list(s.scalars(select(Category).where(Category.is_hidden.is_(False))))
    by_name = {}
    for c in cats:
        by_name.setdefault(c.full_name.lower(), c)
        by_name.setdefault(c.name.lower(), c)
    exp = [c.full_name for c in cats if c.kind == "expense" and c.name != "UPI Payment"]  # D73
    inc = [c.full_name for c in cats if c.kind == "income"]
    return by_name, exp, inc


def _valid(res, direction, by_name, payee_kind=""):
    t = (res.get("type") or "").strip().lower()
    if t not in (OUT_OK if direction == "out" else IN_OK) or t not in TXN_TYPES:
        return None
    kind = TXN_TYPES[t].category_kind
    cat = None
    if kind:
        name = (res.get("category") or "").strip().lower()
        cat = by_name.get(name) or by_name.get(name.split("›")[-1].strip())
        if not cat or cat.kind != kind:
            return None
    try:
        conf = max(0.0, min(1.0, float(res.get("confidence", 0))))
    except (TypeError, ValueError):
        conf = 0.0
    if cat and cat.name == "Salary" and payee_kind == "person":
        return None  # D62: salary never comes from a person
    if cat and cat.name == "UPI Payment":
        return None  # D73: 'UPI Payment' is the default bucket, never an AI answer
    return t, (cat.id if cat else None), conf


MAX_EXAMPLES = 20
_WORD = re.compile(r"[A-Za-z]{3,}")
_NOISE = {
    "UPI",
    "NEFT",
    "IMPS",
    "RTGS",
    "TRANSFER",
    "PAYMENT",
    "INDIA",
    "BANK",
    "LTD",
    "LIMITED",
    "PVT",
    "THE",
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
    "PAY",
    "SENT",
    "RECEIVED",
}


def _words(text: str) -> set:
    return {w.upper() for w in _WORD.findall(text or "")} - _NOISE


def _examples(s, cats_by_id) -> list:
    """The owner's own decisions (manual edits, Review choices, learned rules): one per payee + direction (D60)."""
    out, seen = [], set()
    q = (
        select(Transaction)
        .where(Transaction.tag_source.in_(("manual", "owner", "learned_rule")), Transaction.txn_type != "unclassified")
        .order_by(Transaction.date.desc())
    )
    for t in s.scalars(q):
        k = (t.counterparty_key or t.raw_narration[:40], t.direction)
        if k in seen:
            continue
        seen.add(k)
        c = cats_by_id.get(t.category_id)
        if c and c.name == "UPI Payment":
            continue  # says nothing about the merchant; it only taught the AI to say UPI Payment
        out.append(
            (
                _words(t.raw_narration),
                dict(
                    text=t.raw_narration[:110],
                    dir=t.direction,
                    amount=round(t.amount_paise / 100),
                    type=t.txn_type,
                    category=c.full_name if c else None,
                ),
            )
        )
        if len(out) >= 3000:
            break
    return out


def _pick_examples(pool: list, items: list) -> list:
    """Most similar past decisions to this batch (shared words), then the most recent ones to fill up."""
    if not pool:
        return []
    want = [_words(i["text"]) for i in items]
    scored = []
    for n, (w, e) in enumerate(pool):
        best = max((len(w & x) / (len(w | x) or 1) for x in want), default=0)
        scored.append((-best, n, e))
    scored.sort(key=lambda x: (x[0], x[1]))
    picked = [e for sc, _, e in scored if sc < 0][: MAX_EXAMPLES - 5]
    for _, _, e in sorted(scored, key=lambda x: x[1]):
        if len(picked) >= MAX_EXAMPLES:
            break
        if e not in picked:
            picked.append(e)
    return picked


def run_job(recheck: bool = False):
    """Runs in a background thread. Safe to call again: only one job at a time."""
    if not _lock.acquire(blocking=False):
        return
    try:
        STATUS.update(
            state="running",
            groups=0,
            done=0,
            applied=0,
            suggested=0,
            error="",
            started=time.time(),
            finished=None,
            model=ai.model(),
        )
        st = ai.status()
        if not st["ok"]:
            STATUS.update(state="error", error=st["error"], finished=time.time())
            return
        with session_scope() as s:
            groups = _candidates(s, recheck)
            reps = []
            for (key, direction), ids in groups.items():
                rows = [s.get(Transaction, i) for i in ids]
                rep = max(rows, key=lambda r: r.date)
                acct = s.get(Account, rep.account_id)
                reps.append(
                    dict(
                        key=key,
                        dir=direction,
                        ids=ids,
                        item=dict(
                            id=len(reps),
                            dir=direction,
                            amount=round(rep.amount_paise / 100, 2),
                            text=rep.raw_narration[:160],
                            account=acct.kind,
                            payee_kind=rep.counterparty_kind or "unknown",
                            count=len(ids),
                        ),
                    )
                )
            by_name, exp, inc = _cat_maps(s)
            pool = _examples(s, {c.id: c for c in s.scalars(select(Category))})
        STATUS["groups"] = len(reps)
        STATUS["examples"] = len(pool)
        limit = threshold()
        for i in range(0, len(reps), BATCH):
            chunk = reps[i : i + BATCH]
            items = [dict(c["item"], id=j) for j, c in enumerate(chunk)]
            try:
                results = ai.classify(items, exp, inc, _pick_examples(pool, items))
            except ai.AIUnavailable as e:
                STATUS.update(state="error", error=str(e), finished=time.time())
                return
            got = {}
            for r in results:
                try:
                    got[int(r.get("id"))] = r
                except (TypeError, ValueError):
                    continue
            with session_scope() as s:
                for j, c in enumerate(chunk):
                    v = _valid(got.get(j, {}), c["dir"], by_name, c["item"]["payee_kind"])
                    if not v:
                        continue
                    txn_type, cat_id, conf = v
                    for tid in c["ids"]:
                        t = s.get(Transaction, tid)
                        if not t or t.tag_source in PROTECTED + ("learned_rule",) or t.review_status == "reviewed":
                            continue
                        person_big = (
                            t.counterparty_kind == "person"
                            and t.direction == "out"
                            and t.amount_paise >= PERSON_REVIEW_PAISE
                        )
                        person_in = t.counterparty_kind == "person" and t.direction == "in"  # D53: suggest only
                        if (
                            not recheck
                            and conf >= limit
                            and not person_big
                            and not person_in
                            and txn_type not in LENDING
                        ):
                            t.txn_type, t.category_id = txn_type, cat_id
                            t.tag_source, t.tag_confidence, t.review_status = "ai", conf, "auto_ok"
                            t.ai_suggestion, t.note = "", f"AI ({conf:.0%})"
                            STATUS["applied"] += 1
                        else:
                            t.ai_suggestion = f"{txn_type}|{cat_id or ''}|{conf:.2f}"
                            if t.review_status != "auto_ok":  # small UPI payments stay filed; no new review work
                                t.review_status = "needs_review"
                            STATUS["suggested"] += 1
            STATUS["done"] = min(len(reps), i + BATCH)
        STATUS.update(state="done", finished=time.time())
    except Exception as e:  # noqa: BLE001 — never crash the app from the background job
        STATUS.update(state="error", error=f"{type(e).__name__}: {e}", finished=time.time())
    finally:
        _lock.release()


def start_background(recheck: bool = False) -> bool:
    if STATUS["state"] == "running":
        return False
    threading.Thread(target=run_job, kwargs={"recheck": recheck}, daemon=True, name="ai-tagging").start()
    return True
