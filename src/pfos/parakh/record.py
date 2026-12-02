"""Writing the decision record (table `decisions`). Append-only: every layer that decides, and every answer
the owner gives, adds a row; the newest row is what the line is now."""

from __future__ import annotations

from sqlalchemy import select

from pfos.db.models import Category, DecisionRow, Transaction
from pfos.parakh.decision import Decision
from pfos.parakh.taxonomy import key_for

LAYER_NAMES = {
    "preset": "Platform report",
    "L1": "My rules",
    "L2": "Hard facts",
    "L3": "Merchants",
    "L4": "Near-identical names",
    "L5": "Recurring",
    "L6": "Like my past answers",
    "L7": "Local AI",
    "L8": "Me",
}


def saved_as(d: Decision) -> str:
    if d.layer == "L8":
        return "parked"
    return "auto" if d.review_status == "auto_ok" else "suggested"


def record(s, t: Transaction, d: Decision, category_id: int | None = None, saved: str = "") -> None:
    """A layer's decision for a line (t must have an id: flush first)."""
    s.add(
        DecisionRow(
            transaction_id=t.id,
            layer=d.layer or "L8",
            key=d.key,
            txn_type=d.txn_type,
            category_id=category_id if category_id is not None else d.category_id,
            confidence=d.confidence,
            why=d.why[:200],
            source_ref=d.source_ref[:80],
            saved=saved or saved_as(d),
        )
    )


def record_answer(
    s,
    t: Transaction,
    layer: str,
    saved: str,
    why: str,
    confidence: float,
    source_ref: str = "",
    txn_type: str | None = None,
    category_id: int | None = None,
    key: str = "",
) -> None:
    """An answer for a line: by default what the line is now (the owner's edit, an approved suggestion, a rule
    applied); give txn_type/category_id for a suggestion that was not applied."""
    txn_type = txn_type or t.txn_type
    cat_id = category_id if txn_type != t.txn_type or category_id is not None else t.category_id
    cat = s.get(Category, cat_id) if cat_id else None
    s.add(
        DecisionRow(
            transaction_id=t.id,
            layer=layer,
            key=key or key_for(txn_type, cat.name if cat else None),
            txn_type=txn_type,
            category_id=cat_id,
            confidence=confidence,
            why=why[:200],
            source_ref=source_ref[:80],
            saved=saved,
        )
    )


def history(s, txn_id: int) -> list[dict]:
    """Newest first, ready for a page."""
    rows = s.scalars(
        select(DecisionRow).where(DecisionRow.transaction_id == txn_id).order_by(DecisionRow.id.desc())
    ).all()
    out = []
    for r in rows:
        cat = s.get(Category, r.category_id) if r.category_id else None
        out.append(
            dict(
                layer=r.layer,
                layer_name=LAYER_NAMES.get(r.layer, r.layer),
                key=r.key,
                why=r.why,
                category=cat.full_name if cat else "",
                txn_type=r.txn_type,
                confidence=r.confidence,
                saved=r.saved,
                when=r.created_at,
            )
        )
    return out


def layer_report(s) -> list[dict]:
    """How each layer is doing, read from the record: for every line, the first decision a layer made, and
    whether the line still says that now (an owner change means the layer was wrong). One dict per layer, in
    engine order."""
    first: dict[int, DecisionRow] = {}
    answered: set[int] = set()
    for r in s.scalars(select(DecisionRow).order_by(DecisionRow.id)):
        if r.saved == "owner":
            answered.add(r.transaction_id)
        elif r.transaction_id not in first:
            first[r.transaction_id] = r
    now = (
        {
            t.id: (t.txn_type, t.category_id)
            for t in s.scalars(select(Transaction).where(Transaction.id.in_(list(first))))
        }
        if first
        else {}
    )
    out: dict[str, dict] = {}
    for tid, r in first.items():
        if tid not in now:
            continue
        row = out.setdefault(
            r.layer,
            dict(
                layer=r.layer,
                name=LAYER_NAMES.get(r.layer, r.layer),
                lines=0,
                auto=0,
                suggested=0,
                parked=0,
                checked=0,
                same=0,
                changed=0,
            ),
        )
        row["lines"] += 1
        row[r.saved if r.saved in ("auto", "suggested", "parked") else "auto"] += 1
        if r.layer == "L8":
            row["checked"] += tid in answered
            continue
        if tid in answered:
            row["checked"] += 1
        if (r.txn_type, r.category_id) == now[tid]:
            row["same"] += 1
        else:
            row["changed"] += 1
    order = list(LAYER_NAMES)
    return sorted(out.values(), key=lambda d: order.index(d["layer"]) if d["layer"] in order else 99)
