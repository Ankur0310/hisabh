"""Parakh engine: runs the layers in order for one statement line; the first layer that answers wins.

    preset  a platform report already says what the line is (broker contract notes...)
    L0      clean the line (always)
    L1      my rules
    L2      hard facts
    L3      merchants
    L4      near-identical names
    L8      park it for me (Inbox), with a safe default
L5 (recurring) arrives in M3. L6 and L7 run later, in the background job, over the lines L8 parked.
"""

from __future__ import annotations

from pfos.parakh import l0_clean, l1_my_rules, l2_facts, l3_merchants, l4_near_names, l8_inbox
from pfos.parakh.decision import Decision
from pfos.parakh.taxonomy import key_for


def decide(
    text: str,
    direction: str,
    amount_paise: int,
    aliases=(),
    account_kind: str = "bank",
    rmap: dict | None = None,
    cats_by_id: dict | None = None,
    preset: tuple[str, str | None] | None = None,
) -> Decision:
    if preset:
        txn_type, category = preset
        return Decision(
            txn_type, category, "auto_ok", 1.0, "From platform report", key=key_for(txn_type, category), layer="preset"
        )
    line = l0_clean.clean(text, direction, amount_paise, account_kind)
    return (
        l1_my_rules.decide(line, rmap, cats_by_id)
        or l2_facts.decide(line, aliases)
        or l3_merchants.decide(line)
        or l4_near_names.decide(line, rmap, cats_by_id)
        or l8_inbox.park(line)
    )
