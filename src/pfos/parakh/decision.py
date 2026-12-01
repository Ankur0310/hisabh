"""The one shape every Parakh layer answers in (design doc, section 2)."""

from __future__ import annotations

from dataclasses import dataclass

# Plaid's confidence cut-offs: very high means more than 98% sure, high more than 90%.
BANDS = ((0.98, "very_high"), (0.90, "high"), (0.6, "medium"), (0.0, "low"))


def band(confidence: float) -> str:
    return next(name for floor, name in BANDS if confidence >= floor)


@dataclass
class Decision:
    """What a layer decided for one line. `rule` is the plain "why" shown to the owner."""

    txn_type: str
    category: str | None  # hisabh category name (the shim from `key`), or None
    review_status: str  # auto_ok / needs_review
    confidence: float
    rule: str  # why, in plain words: "Known merchant: Swiggy", "Your rule: Ramesh"
    key: str = ""  # taxonomy key; "" = nothing decided yet
    layer: str = ""  # "L1".."L8", "preset" for platform reports
    category_id: int | None = None  # when the layer already knows the category row (your rules)
    source_ref: str = ""  # rule id, merchant name, model name

    @property
    def why(self) -> str:
        return self.rule

    @property
    def band(self) -> str:
        return band(self.confidence)
