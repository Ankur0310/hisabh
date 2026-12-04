"""L8 — Me: what no layer could decide is left for the owner. Meanwhile it is parked where it does least harm:
small UPI payments in Small daily spends (the owner's limit), other UPI payments in "UPI Payment" (asked about
from ₹3,000, which may be lending), card purchases in Miscellaneous, the rest unclassified. The Inbox and
People pages ask about these; every answer becomes an L1 rule.
"""

from __future__ import annotations

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.rule_keys import RULE_KEYS
from pfos.tagging import builtin_rules
from pfos.tagging.builtin_rules import SMALL, SMALL_RULE

PERSON_CHECK_PAISE = 3_000_00


def park(line: Line) -> Decision:
    def made(txn_type, category, status, conf, why) -> Decision:
        return Decision(txn_type, category, status, conf, why, key=RULE_KEYS.get(why, ""), layer="L8")

    if line.account_kind == "credit_card" and line.direction == "out" and not line.is_upi:
        return made("expense", "Miscellaneous", "needs_review", 0.3, "Card purchase (default)")
    if (
        line.direction == "out" and line.is_upi and 0 < line.amount_paise < builtin_rules.small_limit()
    ):  # looked up each time: the owner's setting
        return made("expense", SMALL, "auto_ok", 0.9, SMALL_RULE)
    if line.direction == "out" and line.is_upi:
        status = "needs_review" if line.amount_paise >= PERSON_CHECK_PAISE else "auto_ok"
        return made("expense", "UPI Payment", status, 0.5, "UPI payment (default)")
    return made("unclassified", None, "needs_review", 0.0, "No rule matched")
