"""L0 — Clean the line: raw narration -> the fields every later layer reads.

Nothing is decided here. Shop or person comes from the UPI handle's local part (pfos.tagging.counterparty);
a payment gateway in front of the merchant ("RAZORPAY*ASTROTALK", "PAYU-NYKAA") is split off, so L3 looks up
the merchant, never the gateway.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pfos.tagging.counterparty import extract

GATEWAYS = (
    "RAZORPAY", "RZP", "PAYU", "BILLDESK", "CASHFREE", "CCAVENUE", "PAYTM PG", "PAYTMPG", "JUSPAY", "EASEBUZZ",
    "INSTAMOJO", "PINELABS", "PHONEPE PG", "AMAZON PAY", "PAYGLOCAL",
)  # fmt: skip
_GATEWAY = re.compile(
    r"\b(" + "|".join(re.escape(g) for g in GATEWAYS) + r")\s*[*\-/:]\s*([A-Z0-9][A-Z0-9 &.'\-]{2,40})", re.I
)
_CHANNELS = (
    ("upi", re.compile(r"^(SURCHARGE_FEE/)?UPI\b|/UPI\b", re.I)),
    ("imps", re.compile(r"\bIMPS\b", re.I)),
    ("neft", re.compile(r"\bNEFT\b", re.I)),
    ("rtgs", re.compile(r"\bRTGS\b", re.I)),
    ("nach", re.compile(r"\b(NACH|ACH|ECS)\b", re.I)),
    ("atm", re.compile(r"\bATM\b|\bCASH WDL\b", re.I)),
    ("card", re.compile(r"^POS\b|\bECOM\b|\bPOS\s", re.I)),
)


@dataclass(frozen=True)
class Line:
    text: str
    direction: str
    amount_paise: int
    account_kind: str
    channel: str  # upi / imps / neft / rtgs / nach / atm / card / other
    payee: str  # name as the bank printed it
    key: str  # payee key used by rules (unchanged by L0, so saved rules keep matching)
    kind: str  # person / business / unknown
    handle: str  # UPI handle, if printed
    gateway: str  # "RAZORPAY" when a gateway stands in front of the merchant, else ""
    merchant_text: str  # what L3 should look up: the merchant behind the gateway, or the whole line

    @property
    def is_upi(self) -> bool:
        return self.channel == "upi"


def channel_of(text: str, account_kind: str = "bank") -> str:
    for name, rx in _CHANNELS:
        if rx.search(text):
            return name
    return "card" if account_kind == "credit_card" else "other"


def split_gateway(text: str) -> tuple[str, str]:
    """'POS RAZORPAY*ASTROTALK BLR' -> ('RAZORPAY', 'ASTROTALK BLR'); no gateway -> ('', '')."""
    m = _GATEWAY.search(text or "")
    if not m:
        return "", ""
    return m.group(1).upper(), m.group(2).strip()


def clean(text: str, direction: str = "out", amount_paise: int = 0, account_kind: str = "bank") -> Line:
    text = text or ""
    cp = extract(text)
    gateway, behind = split_gateway(text)
    return Line(
        text=text,
        direction=direction,
        amount_paise=amount_paise,
        account_kind=account_kind,
        channel=channel_of(text, account_kind),
        payee=cp.name,
        key=cp.key,
        kind=cp.kind,
        handle=cp.vpa,
        gateway=gateway,
        merchant_text=behind or text,
    )
