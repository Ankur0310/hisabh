"""The owner's exchange rates (rupees per unit), kept in settings as 'fx:CAD' = '61.20'."""

from pfos import settings_store
from pfos.ledger.fx import CURRENCIES, MICRO, parse_rate


def rate_micro(currency: str) -> int | None:
    if currency == "INR":
        return MICRO
    text = settings_store.get(f"fx:{currency}", "") or ""
    try:
        return parse_rate(text) if text else None
    except ValueError:
        return None


def set_rate(currency: str, text: str) -> int:
    value = parse_rate(text)
    settings_store.set(f"fx:{currency}", text.replace("₹", "").replace(",", "").strip())
    return value


def rates() -> dict:
    return {c: rate_micro(c) for c in CURRENCIES if c != "INR"}
