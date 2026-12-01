"""L4 — Near-identical names: my rule for a shop whose name the bank printed a little differently
("NEW BALAJI MEDICAL" / "NEW BALAJI MEDICALS"). Shops only, never people, loans or own transfers; the matching
and its guards live in pfos.tagging.learned (RuleMap.similar, similar_key).
"""

from __future__ import annotations

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.l1_my_rules import from_rule
from pfos.tagging.learned import LENDING, PERSON_REVIEW_PAISE, RuleMap


def decide(line: Line, rmap: dict | None, cats_by_id: dict | None = None) -> Decision | None:
    if line.kind != "business" or not isinstance(rmap, RuleMap):
        return None
    rule = rmap.similar(line.key, line.direction)
    if rule is None or (rule.txn_type in LENDING and line.amount_paise < PERSON_REVIEW_PAISE):
        return None
    return from_rule(rule, cats_by_id, "L4", 0.95, " (similar name)")
