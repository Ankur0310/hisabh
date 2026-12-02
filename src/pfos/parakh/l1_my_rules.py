"""L1 — My rules: the answers the owner gave, as rules for that payee. They run first: my answer always wins.

Rules live in the owner's database (pfos.db.models.Rule, built by pfos.tagging.learned). This layer only
matches the exact payee; a near-identical shop name is L4. A series answered in the Inbox (L5) is a rule too,
bounded by amount: it comes first when the amount fits, so ₹18,000 to Ramesh is rent and ₹500 is still asked.
"""

from __future__ import annotations

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.taxonomy import key_for
from pfos.tagging.learned import LENDING, PERSON_REVIEW_PAISE, series_for


def decide(line: Line, rmap: dict | None, cats_by_id: dict | None = None) -> Decision | None:
    if rmap is None:
        return None
    sr = series_for(rmap, line.key, line.direction, line.amount_paise)
    if sr is not None:  # a series you answered in the Inbox, bounded by amount
        d = from_rule(sr, cats_by_id, "L1", 1.0, " (series)")
        d.source_ref = f"series:{sr.id}"
        d.key = sr.key or d.key
        return d
    rule = rmap.get((line.key, line.direction))
    if rule is None or (rule.txn_type in LENDING and line.amount_paise < PERSON_REVIEW_PAISE):
        return None
    return from_rule(rule, cats_by_id, "L1", 1.0, "")


def from_rule(rule, cats_by_id: dict | None, layer: str, confidence: float, note: str) -> Decision:
    cat = cats_by_id.get(rule.category_id) if (cats_by_id and rule.category_id) else None
    return Decision(
        rule.txn_type,
        cat,
        "auto_ok",
        confidence,
        f"Your rule: {rule.counterparty_name}{note}",
        key=key_for(rule.txn_type, cat),
        layer=layer,
        category_id=rule.category_id,
        source_ref=f"rule:{rule.id}",
    )
