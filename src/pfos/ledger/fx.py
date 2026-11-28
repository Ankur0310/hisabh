"""Money in other currencies: amounts stay in their own minor units; the ledger also carries rupees at a
rate the owner set (rupees per unit x 1,000,000, so 61.20 is 61_200_000)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CURRENCIES: dict[str, str] = {  # code -> symbol shown before the amount
    "INR": "₹",
    "USD": "US$",
    "CAD": "C$",
    "GBP": "£",
    "EUR": "€",
    "AED": "AED ",
    "SGD": "S$",
    "AUD": "A$",
}
MICRO = 1_000_000


def parse_rate(text: str) -> int:
    """'61.2' / '61.20' / '₹61.2' -> 61_200_000. Raises ValueError for anything else."""
    cleaned = text.replace("₹", "").replace(",", "").strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation as e:
        raise ValueError(f"Not a rate: {text!r}") from e
    if value <= 0 or value > 100_000:
        raise ValueError(f"Rate out of range: {text!r}")
    return int((value * MICRO).to_integral_value(ROUND_HALF_UP))


def to_inr(minor: int, rate_micro: int) -> int:
    """Foreign minor units (cents) -> paise at the rate, never rounding a real amount down to zero."""
    paise = int((Decimal(minor) * Decimal(rate_micro) / MICRO).to_integral_value(ROUND_HALF_UP))
    if paise == 0 and minor:
        return 1 if minor > 0 else -1
    return paise


def fmt(minor: int, currency: str) -> str:
    """Western grouping for other currencies: 123456 CAD cents -> 'C$1,234.56'."""
    sign = "−" if minor < 0 else ""
    whole, cents = divmod(abs(minor), 100)
    return f"{sign}{CURRENCIES.get(currency, currency + ' ')}{whole:,}.{cents:02d}"
