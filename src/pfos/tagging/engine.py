"""Background AI tagging job (D43): one question per payee, applied to all its transactions.

A run reads the waiting rows, asks the local AI and keeps every answer in memory (PROPOSALS); it writes
nothing to the database while it works. When it finishes, the owner sees the answers and saves the ones
they tick in one go (`save`); the rest are kept as the AI's best guess for the Inbox, or everything is
dropped (`discard`). Answers not saved are lost if the app stops, and the next run asks again."""

import re
import threading
import time
from collections import defaultdict

from sqlalchemy import or_, select

from pfos import settings_store
from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.tagging import ai, similar, starter
from pfos.tagging.counterparty import upi_note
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
PROPOSALS: list[dict] = []  # the last run's answers, one per payee group, until saved or discarded
STATUS = {
    "state": "idle",  # idle | running | review (answers waiting for the owner) | done | error
    "groups": 0,
    "done": 0,
    "sure": 0,  # answers so far that look sure (ticked for saving)
    "unsure": 0,
    "applied": 0,  # after saving: lines given the AI's category
    "suggested": 0,  # after saving: lines that keep the AI's answer as a best guess
    "error": "",
    "started": None,
    "finished": None,
    "model": "",
    "people": 0,  # payee groups that are people: left for the owner, not asked of the AI
    "similar": 0,  # payee groups answered from your own past answers, without the AI
    "matcher": "",  # the embedding model used for that, or "" (letters)
    "money_in": 0,  # payee groups of money coming in: left for the owner (who sent it decides what it is)
}


def threshold() -> float:
    try:
        return float(settings_store.get("ai_threshold", "0.85"))
    except ValueError:
        return 0.85


def _candidates(s, recheck: bool = False, people: list | None = None):
    """Payee groups for the AI. Payments to and from people are left out (D-people): a statement line can't
    show whether money to a person is a loan, family or your own account, so the app asks you instead.
    Their group keys go into `people` when a list is given."""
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
    for k in list(groups):
        if all(r.counterparty_kind == "person" for r in rows[k]):
            del groups[k]
            if people is not None:
                people.append(k)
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


NOT_FOR_AI = ("people", "loan", "transfer", "income")
NOT_ANSWERS = ("other.small_spends", "other.upi_unknown", "other.failed")


def ai_keys(s) -> tuple[list[tuple[str, str, str]], dict[str, tuple[str, int | None]]]:
    """The closed list the local AI picks from (Parakh taxonomy keys for spending, with the categories you
    have), and key -> (type, category id)."""
    from pfos.parakh.categories import ids_by_name
    from pfos.parakh.taxonomy import KEYS

    cats = ids_by_name(s)
    menu, to = [], {}
    for k in KEYS:
        if (
            k.key.split(".")[0] in NOT_FOR_AI
            or k.key in NOT_ANSWERS
            or k.txn_type not in ("expense", "fee", "investment")
        ):
            continue
        cid = cats.get(k.category) if k.category else None
        if k.category and cid is None:
            continue
        menu.append((k.key, k.label, k.about))
        to[k.key] = (k.txn_type, cid)
    return menu, to


def _choices(res: dict, keymap: dict, direction: str, by_name: dict, payee_kind: str = "") -> list:
    """The model's answers for one item, best first: [(type, category id, confidence, key)], at most two.
    Answers in the older {type, category} shape are read too."""
    out: list[tuple[str, int | None, float, str]] = []
    if isinstance(res.get("keys"), list):
        for e in res["keys"]:
            if not isinstance(e, dict) or str(e.get("key", "")).strip() not in keymap:
                continue
            k = str(e["key"]).strip()
            try:
                conf = max(0.0, min(1.0, float(e.get("confidence", 0))))
            except (TypeError, ValueError):
                conf = 0.0
            t, c = keymap[k]
            if all((t, c) != (x[0], x[1]) for x in out):
                out.append((t, c, conf, k))
    else:
        v = _valid(res, direction, by_name, payee_kind)
        if v:
            out.append((*v, ""))
    return out[:2]


def _key_example(e: dict, keymap: dict) -> dict | None:
    """A past decision as the AI is shown it: {text, amount, key}. Spending on shops only."""
    from pfos.parakh.taxonomy import key_for

    if e.get("dir") != "out":
        return None
    cat = (e.get("category") or "").split("›")[-1].strip() or None
    k = key_for(e.get("type", ""), cat)
    if k not in keymap:
        return None
    out = dict(text=e["text"], amount=e.get("amount"), key=k)
    if e.get("common"):
        out["common"] = True
    return out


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
        PROPOSALS.clear()
        STATUS.update(
            state="running",
            groups=0,
            done=0,
            sure=0,
            unsure=0,
            people=0,
            money_in=0,
            similar=0,
            matcher="",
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
            people: list = []
            groups = _candidates(s, recheck, people)
            STATUS["people"] = len(people)
            reps = []
            for (key, direction), ids in groups.items():
                if direction == "in":  # L6 and L7 are for spending only (design doc, sections 10 and 11)
                    STATUS["money_in"] += 1
                    continue
                rows = [s.get(Transaction, i) for i in ids]
                rep = max(rows, key=lambda r: r.date)
                acct = s.get(Account, rep.account_id)
                reps.append(
                    dict(
                        key=key,
                        dir=direction,
                        ids=ids,
                        name=rep.counterparty_name or key,
                        total=sum(r.amount_paise for r in rows),
                        biggest=max(r.amount_paise for r in rows),
                        item=dict(
                            id=len(reps),
                            dir=direction,
                            amount=round(rep.amount_paise / 100, 2),
                            text=rep.raw_narration[:160],
                            **({"note": nt} if (nt := upi_note(rep.raw_narration)) else {}),
                            account=acct.kind,
                            payee_kind=rep.counterparty_kind or "unknown",
                            count=len(ids),
                        ),
                    )
                )
            by_name, exp, inc = _cat_maps(s)
            menu, keymap = ai_keys(s)
            pool = _examples(s, {c.id: c for c in s.scalars(select(Category))})
            # the starting layer: common examples after the owner's own (their decisions come first)
            pool += [(_words(e["text"]), e) for e in starter.examples(set(exp) | set(inc))]
            pool = [(w, x) for w, e in pool if (x := _key_example(e, keymap)) is not None]
            past = similar.answers(s) + similar.merchant_answers(s)
        STATUS["groups"] = len(reps)
        STATUS["examples"] = len(pool)
        limit = threshold()
        labels = {c.id: c.full_name for c in by_name.values()}
        found: list[dict] = []
        # layer B: a close match among your own past answers, before the AI is asked
        index = similar.Index(past, similar.embed_model())
        STATUS["matcher"] = index.model
        ask = []
        for c in reps:
            sug = index.suggest(c["item"]["text"], c["dir"], c["key"])
            if sug is None:
                ask.append(c)
                continue
            found.append(
                dict(
                    gid=len(found),
                    name=c["name"],
                    text=c["item"]["text"],
                    dir=c["dir"],
                    ids=c["ids"],
                    count=len(c["ids"]),
                    total=c["total"],
                    txn_type=sug.txn_type,
                    cat_id=sug.cat_id,
                    label=labels.get(sug.cat_id) if sug.cat_id else TXN_TYPES[sug.txn_type].label,
                    conf=sug.conf,
                    sure=sug.sure and not recheck,
                    why=sug.why,
                    source="similar",
                )
            )
            STATUS["similar"] += 1
            STATUS["sure" if sug.sure and not recheck else "unsure"] += 1
        STATUS["done"] = len(reps) - len(ask)
        for i in range(0, len(ask), BATCH):
            chunk = ask[i : i + BATCH]
            items = []
            for j, c in enumerate(chunk):
                it = {k: v for k, v in c["item"].items() if k not in ("dir", "payee_kind")}
                hint = index.hint(c["item"]["text"])
                items.append(dict(it, id=j, **({"hint": hint} if hint else {})))
            try:
                results = ai.classify(items, menu, _pick_examples(pool, items))
            except ai.AIUnavailable as e:
                STATUS.update(state="error", error=str(e), finished=time.time())
                return
            got = {}
            for r in results:
                try:
                    got[int(r.get("id"))] = r
                except (TypeError, ValueError):
                    continue
            for j, c in enumerate(chunk):
                res = got.get(j, {})
                picks = _choices(res, keymap, c["dir"], by_name, c["item"]["payee_kind"])
                if not picks:
                    continue
                txn_type, cat_id, conf, key = picks[0]
                alt = picks[1] if len(picks) > 1 else None
                reason = " ".join(str(res.get("reason") or "").split()[:12])
                person = c["item"]["payee_kind"] == "person"
                why = (
                    "You asked to check again"
                    if recheck
                    else "Not sure enough"
                    if conf < limit
                    else "Money to or from a person: please check"
                    if person and (c["dir"] == "in" or c["biggest"] >= PERSON_REVIEW_PAISE)
                    else "Lending: please check"
                    if txn_type in LENDING
                    else ""
                )
                found.append(
                    dict(
                        gid=len(found),
                        name=c["name"],
                        text=c["item"]["text"],
                        dir=c["dir"],
                        ids=c["ids"],
                        count=len(c["ids"]),
                        total=c["total"],
                        txn_type=txn_type,
                        cat_id=cat_id,
                        label=labels.get(cat_id) if cat_id else TXN_TYPES[txn_type].label,
                        conf=conf,
                        sure=not why,
                        why=why,
                        source="ai",
                        key=key,
                        reason=reason,
                        alt_value=f"{alt[0]}|{alt[1] or ''}" if alt else "",
                        alt_label=(labels.get(alt[1]) if alt[1] else TXN_TYPES[alt[0]].label) if alt else "",
                    )
                )
                STATUS["sure" if not why else "unsure"] += 1
            STATUS["done"] = len(reps) - len(ask) + min(len(ask), i + BATCH)
        found.sort(key=lambda p: (not p["sure"], -p["total"]))
        PROPOSALS[:] = found
        STATUS.update(state="review" if found else "done", finished=time.time())
        return
    except Exception as e:  # noqa: BLE001 — never crash the app from the background job
        STATUS.update(state="error", error=f"{type(e).__name__}: {e}", finished=time.time())
    finally:
        _lock.release()


def start_background(recheck: bool = False) -> bool:
    if STATUS["state"] == "running":
        return False
    threading.Thread(target=run_job, kwargs={"recheck": recheck}, daemon=True, name="ai-tagging").start()
    return True


def save(ticked: set[int] | None = None, choices: dict[int, tuple[str, int | None]] | None = None) -> dict:
    """Write the run's answers in one go.

    Ticked groups get their answer, or the owner's correction from `choices` (gid -> (type, category)),
    and each becomes a rule for that payee, so later statements are sorted the same way without asking.
    The rest keep the AI's answer as a best guess for the Inbox. None = the ones that looked sure.
    Lines the owner has decided since are left alone."""
    from pfos.tagging import learned

    if ticked is None:
        ticked = {p["gid"] for p in PROPOSALS if p["sure"]}
    from pfos.parakh.record import record_answer

    choices = choices or {}
    model = STATUS.get("model") or ""
    out = {"applied": 0, "suggested": 0, "rules": 0, "changed": 0, "similar": 0}
    with session_scope() as s:
        for p in PROPOSALS:
            pick = choices.get(p["gid"])
            changed = pick is not None and pick != (p["txn_type"], p["cat_id"])
            txn_type, cat_id = pick if pick is not None else (p["txn_type"], p["cat_id"])
            first = None
            for tid in p["ids"]:
                t = s.get(Transaction, tid)
                if not t or t.tag_source in PROTECTED + ("learned_rule",) or t.review_status == "reviewed":
                    continue
                layer = "L6" if p.get("source") == "similar" else "L7"
                if p["gid"] in ticked:
                    t.txn_type, t.category_id, t.ai_suggestion, t.splits = txn_type, cat_id, "", []
                    if changed:  # the owner's own answer
                        t.tag_source, t.tag_confidence, t.review_status = "owner", 1.0, "reviewed"
                        t.note = "Your answer (the AI suggested otherwise)"
                    else:  # the AI's answer, approved by the owner: a rule from now on
                        t.tag_source, t.tag_confidence, t.review_status = "learned_rule", p["conf"], "auto_ok"
                        t.note = (
                            f"Like your past answers ({p['conf']:.0%}), approved by you"
                            if p.get("source") == "similar"
                            else f"AI ({p['conf']:.0%}), approved by you"
                        )
                    record_answer(
                        s, t, "L8" if changed else layer, "owner", t.note, 1.0 if changed else p["conf"], model
                    )
                    out["applied"] += 1
                    first = first or t
                else:
                    t.ai_suggestion = f"{p['txn_type']}|{p['cat_id'] or ''}|{p['conf']:.2f}"
                    why = p.get("why") or f"AI ({p['conf']:.0%})"
                    record_answer(s, t, layer, "suggested", why, p["conf"], model, p["txn_type"], p["cat_id"])
                    if t.review_status != "auto_ok":  # small UPI payments stay filed; no new review work
                        t.review_status = "needs_review"
                    out["suggested"] += 1
            if first is not None:
                s.flush()
                out["similar"] += learned.learn(s, first, note_answer=False)
                out["rules"] += 1 if first.counterparty_key else 0
                out["changed"] += 1 if changed else 0
    PROPOSALS.clear()
    STATUS.update(state="done", applied=out["applied"], suggested=out["suggested"])
    return out


def discard() -> None:
    PROPOSALS.clear()
    STATUS.update(state="done", applied=0, suggested=0)
