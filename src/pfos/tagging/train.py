"""Train page (D69): you check the AI 5–10 payees at a time, biggest money first; every answer becomes a rule
(unless you untick Remember) and is counted in the AI's report card."""

import json
from collections import Counter, defaultdict

from sqlalchemy import and_, or_, select

from pfos import settings_store
from pfos.db.models import Account, Category, Transaction
from pfos.domain.types import TXN_TYPES
from pfos.tagging.learned import PROTECTED, fill_counterparty

SYSTEM_TAGS = (
    "learned_rule",
    "booked_gain",
    "us_value",
    "reconcile",
    "us_mirror",
    "ipo_mirror",
    "bond_mirror",
    "card_mirror",
    "transfer_match",
)
KINDS = ("bank", "cash", "credit_card")


def _label(txn_type, cat_id, cats):
    tt = TXN_TYPES.get(txn_type)
    if not tt:
        return txn_type
    c = cats.get(cat_id)
    if c and txn_type in ("expense", "income"):
        return c.full_name
    return f"{tt.label} · {c.full_name}" if c else tt.label


def _eligible(s):
    """Lines nobody has decided yet (cached for the rest of this database session: the Inbox asks twice)."""
    hit = s.info.get("train_eligible")
    if hit is not None:
        return hit
    s.info["train_eligible"] = out = _eligible_now(s)
    return out


def _eligible_now(s):
    kinds = {a.id: a for a in s.scalars(select(Account)) if a.kind in KINDS}
    q = select(Transaction).where(
        Transaction.transfer_group_id.is_(None),
        Transaction.account_id.in_(list(kinds)),
        or_(  # undecided, or marked checked but still without a category
            and_(
                Transaction.review_status != "reviewed",
                or_(Transaction.tag_source.is_(None), Transaction.tag_source.notin_(PROTECTED + SYSTEM_TAGS)),
            ),
            Transaction.txn_type == "unclassified",
        ),
    )
    from sqlalchemy.orm import selectinload

    from pfos.tagging.builtin_rules import SMALL_RULE

    small = f"Rule: {SMALL_RULE}"  # D74: decided by your small-spends setting
    q = q.options(selectinload(Transaction.splits))  # splits in one query, not one per line
    return [t for t in s.scalars(q) if not t.splits and t.note != small], kinds


def groups(s) -> list:
    """All payee groups you haven't decided, biggest total first."""
    from pfos.db.models import ImportFile
    from pfos.tagging.counterparty import extract, upi_note

    rows, accts = _eligible(s)
    cats = {c.id: c for c in s.scalars(select(Category))}
    files = {f.id: f for f in s.scalars(select(ImportFile))}
    by = defaultdict(list)
    for t in rows:
        fill_counterparty(t)
        handle = (extract(t.raw_narration).vpa or "").lower()[:24]  # D71: INDmoney MF vs ETF vs stocks = separate cards
        by[(t.counterparty_key or f"id{t.id}", t.direction, handle)].append(t)
    out = []
    for (key, d, handle), ts in by.items():
        ts.sort(key=lambda t: t.date)
        sugg = Counter(t.ai_suggestion for t in ts if t.ai_suggestion)
        cur = Counter((t.txn_type, t.category_id) for t in ts).most_common(1)[0][0]
        src_t = Counter(t.tag_source or "none" for t in ts).most_common(1)[0][0]
        upi = next((c.id for c in cats.values() if c.name == "UPI Payment" and c.parent_id is None), None)
        sugg = Counter({k: v for k, v in sugg.items() if k.split("|")[1] != str(upi)})  # D73
        if sugg:
            st, sc, conf = sugg.most_common(1)[0][0].split("|")
            value, source, conf = f"{st}|{sc}", "ai", float(conf or 0)
            label = _label(st, int(sc) if sc.isdigit() else None, cats)
        else:
            value = f"{cur[0]}|{cur[1] or ''}"
            label = _label(cur[0], cur[1], cats)
            note = Counter(t.note for t in ts).most_common(1)[0][0] or ""
            default = (
                cur[0] == "unclassified"
                or "default" in note
                or "No rule" in note
                or (cur[1] is not None and cur[1] == upi)
            )  # D73: UPI Payment = undecided
            source = "default" if default else ("ai" if src_t == "ai" else "rule")
            conf = 0 if default else max((t.tag_confidence or 0) for t in ts)
        detail = [
            dict(
                id=t.id,
                date=t.date,
                account=accts[t.account_id].name,
                amount=t.amount_paise,
                text=t.raw_narration,
                tag=_label(t.txn_type, t.category_id, cats),
                note=t.note or "",
                file_id=t.import_id,
                file=(files[t.import_id].original_name if t.import_id in files else ""),
            )
            for t in sorted(ts, key=lambda t: (t.date, t.id), reverse=True)
        ]
        must_choose = value.startswith("unclassified") or (upi is not None and value == f"expense|{upi}")
        out.append(
            dict(
                gid=f"{key}|{d}|{handle}",
                handle=handle,
                rows=detail,
                must_choose=must_choose,
                key=key,
                dir=d,
                name=ts[-1].counterparty_name or key,
                kind=ts[-1].counterparty_kind or "",
                ids=[t.id for t in ts],
                count=len(ts),
                total=sum(t.amount_paise for t in ts),
                first=ts[0].date,
                last=ts[-1].date,
                samples=list(dict.fromkeys(t.raw_narration[:90] for t in ts))[:2],
                note=next((n for t in reversed(ts) if (n := upi_note(t.raw_narration))), ""),
                accounts=sorted({accts[t.account_id].name for t in ts}),
                current=_label(cur[0], cur[1], cats),
                value=value,
                label=label,
                source=source,
                conf=conf,
                rule=(Counter(t.note for t in ts).most_common(1)[0][0] or ""),
            )
        )
    out.sort(key=lambda g: -g["total"])
    return out


# ---------------------------------------------------------------- report card
def stats() -> dict:
    try:
        st = json.loads(settings_store.get("train_stats", "{}") or "{}")
    except ValueError:
        st = {}
    for k in ("ai", "rule", "default"):
        st.setdefault(k, {"ok": 0, "wrong": 0})
    st.setdefault("recent_ai", [])
    st.setdefault("wrong_by", {})
    return st


def record(source: str, ok: bool, label: str):
    st = stats()
    st[source]["ok" if ok else "wrong"] += 1
    if source == "ai":
        st["recent_ai"] = (st["recent_ai"] + [1 if ok else 0])[-50:]
    if not ok:
        st["wrong_by"][label] = st["wrong_by"].get(label, 0) + 1
    settings_store.set("train_stats", json.dumps(st))


def report(st=None) -> dict:
    st = st or stats()

    def rate(d):
        n = d["ok"] + d["wrong"]
        return (round(100 * d["ok"] / n) if n else None, n)

    ai_rate, ai_n = rate(st["ai"])
    rec = st["recent_ai"]
    return {
        "ai": ai_rate,
        "ai_n": ai_n,
        "rule": rate(st["rule"])[0],
        "rule_n": rate(st["rule"])[1],
        "recent": round(100 * sum(rec) / len(rec)) if rec else None,
        "recent_n": len(rec),
        "wrong_by": sorted(st["wrong_by"].items(), key=lambda kv: -kv[1])[:5],
        "ready": len(rec) >= 30 and sum(rec) / len(rec) >= 0.9,
    }


# ---------------------------------------------------------------- facts the owner taught
def facts() -> list:
    from pfos.tagging.ai import facts as f

    return f()


def add_fact(text: str):
    text = " ".join((text or "").split())[:200]
    if not text:
        return
    cur = facts()
    if text not in cur:
        settings_store.set("owner_facts", json.dumps((cur + [text])[-60:]))


def delete_fact(i: int):
    cur = facts()
    if 0 <= i < len(cur):
        cur.pop(i)
        settings_store.set("owner_facts", json.dumps(cur))


# ---------------------------------------------------------------- skipped cards (D72)
def skipped() -> set:
    try:
        return set(json.loads(settings_store.get("train_skipped", "[]") or "[]"))
    except ValueError:
        return set()


def set_skipped(gids: set):
    settings_store.set("train_skipped", json.dumps(sorted(gids)[-2000:]))
