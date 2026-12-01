"""L2 — Hard facts: lines whose meaning is certain from structure, not from the shop's name.

Own transfers (my name on the line), card bill payments, bank fees, GST, interest, dividends, salary from a
company, investment platforms, card EMIs. The rules themselves are pfos.tagging.builtin_rules (RULES and
CARD_RULES); this layer takes the ones whose taxonomy key is in FACT_GROUPS. Failed payments and loan EMIs are
paired after import (pfos.match.failed, pfos.services.loans) because they need two lines or a loan account.
"""

from __future__ import annotations

import re

from pfos.parakh.decision import Decision
from pfos.parakh.l0_clean import Line
from pfos.parakh.rule_keys import RULE_KEYS
from pfos.tagging.builtin_rules import CARD_RULES, RULES, is_owner_payee

FACT_GROUPS = {"transfer", "invest", "loan", "fee", "income", "tax"}


def is_fact(rule) -> bool:
    return RULE_KEYS[rule.name].split(".", 1)[0] in FACT_GROUPS


def _from(rule) -> Decision:
    return Decision(
        rule.txn_type, rule.category, "auto_ok", rule.confidence, rule.name, key=RULE_KEYS[rule.name], layer="L2"
    )


def decide(line: Line, aliases=()) -> Decision | None:
    text, up = line.text, line.text.upper()
    if line.account_kind == "credit_card":
        for r in CARD_RULES:
            if (not r.direction or r.direction == line.direction) and r.rx.search(text):
                return _from(r)
        if line.direction == "in" and re.search(r"REFUND|REVERSAL|REVERSED", up):
            # a refund on a card: which purchase it returns is the owner's call (category = the purchase's)
            return Decision("unclassified", None, "needs_review", 0.0, "Card refund (choose category)", layer="L2")
    for a in aliases:
        if a and a in up and re.search(r"IMPS|NEFT|UPI|RTGS|TRANSFER|TRF", up):
            why = "Own account (your name in narration)"
            return Decision("transfer", None, "auto_ok", 0.9, why, key=RULE_KEYS[why], layer="L2")
    for r in RULES:
        if is_fact(r) and (not r.direction or r.direction == line.direction) and r.rx.search(text):
            return _from(r)
    if line.is_upi and aliases and is_owner_payee(line.payee, aliases):
        why = "Own account (your name, shortened)"
        return Decision("transfer", None, "auto_ok", 0.85, why, key=RULE_KEYS[why], layer="L2")
    return None
