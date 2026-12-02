"""L3 — Merchants: kinds of shop by wording (built-in rules that are not facts), then the merchant list by
UPI handle or name, in the public merchants/ directory (pfos.parakh.merchant_db). A gateway in front of the
merchant was split off by L0, so the lookup sees the merchant.

How sure (design doc, section 7): a confirmed merchant found by its UPI handle 0.97; by name 0.9, unless the
payee looks like a person (then it is only a suggestion); an entry still marked "suggested" is a suggestion.
"""

from __future__ import annotations

import re

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.l2_facts import is_fact
from pfos.parakh.rule_keys import RULE_KEYS
from pfos.tagging.builtin_rules import RULES

CAME_BACK = re.compile(r"REFUND|REVERS|RVSL|RETURN", re.I)


def decide(line: Line) -> Decision | None:
    """A known merchant first (it names the shop), then a kind of shop from the wording ("PHARMACY", "SPORTS")."""
    known = known_merchant(line)
    if known is not None:
        return known
    for r in RULES:
        if not is_fact(r) and (not r.direction or r.direction == line.direction) and r.rx.search(line.text):
            return Decision(r.txn_type, r.category, "auto_ok", r.confidence, r.name, key=RULE_KEYS[r.name], layer="L3")
    return None


BY_HANDLE, BY_NAME, UNSURE = 0.97, 0.9, 0.6


def known_merchant(line: Line) -> Decision | None:
    from pfos.tagging.merchants import find_hit

    hit = find_hit(line.merchant_text) or (find_hit(line.text) if line.gateway else None)
    if not hit:
        return None
    m = hit.merchant
    why = f"Known merchant: {m.name}" + (f" (via {line.gateway.title()})" if line.gateway else "")
    sure = m.confirmed and (hit.by == "handle" or line.kind != "person")
    if not sure:
        why += " (check: " + ("not yet confirmed" if not m.confirmed else "the payee looks like a person") + ")"
    conf = UNSURE if not sure else BY_HANDLE if hit.by == "handle" else BY_NAME
    status = "auto_ok" if sure else "needs_review"

    def made(txn_type: str, category: str | None, k: str) -> Decision:
        return Decision(txn_type, category, status, conf, why, key=k, layer="L3", source_ref=f"merchant:{m.id}")

    if line.direction == "out":
        return made(m.txn_type, m.category, m.key)
    if m.txn_type == "investment":
        return made("investment_withdrawal", None, "invest.withdrawal")
    if m.txn_type == "expense" and CAME_BACK.search(line.text):
        return made("refund", m.category, m.key)
    return None
