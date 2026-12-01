"""L3 — Merchants: kinds of shop by wording (built-in rules that are not facts), then the merchant list by
UPI handle or name. The list is pfos.tagging.merchant_list today and moves to the public merchants/ directory
in M2. A gateway in front of the merchant was split off by L0, so the lookup sees the merchant.
"""

from __future__ import annotations

import re

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.l2_facts import is_fact
from pfos.parakh.rule_keys import MERCHANT_KEYS, RULE_KEYS
from pfos.tagging.builtin_rules import RULES

CAME_BACK = re.compile(r"REFUND|REVERS|RVSL|RETURN", re.I)


def decide(line: Line) -> Decision | None:
    for r in RULES:
        if not is_fact(r) and (not r.direction or r.direction == line.direction) and r.rx.search(line.text):
            return Decision(r.txn_type, r.category, "auto_ok", r.confidence, r.name, key=RULE_KEYS[r.name], layer="L3")
    return known_merchant(line)


def known_merchant(line: Line) -> Decision | None:
    from pfos.tagging.merchants import find

    m = find(line.merchant_text) or (find(line.text) if line.gateway else None)
    if not m:
        return None
    why = f"Known merchant: {m.name}" + (f" (via {line.gateway.title()})" if line.gateway else "")
    key = MERCHANT_KEYS[m.name]

    def made(txn_type: str, category: str | None, k: str) -> Decision:
        return Decision(txn_type, category, "auto_ok", 0.85, why, key=k, layer="L3", source_ref=f"merchant:{m.name}")

    if line.direction == "out":
        return made(m.txn_type, m.category, key)
    if m.txn_type == "investment":
        return made("investment_withdrawal", None, "invest.withdrawal")
    if m.txn_type == "expense" and CAME_BACK.search(line.text):
        return made("refund", m.category, key)
    return None
