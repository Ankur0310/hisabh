"""Helpers for reading HTML form values."""

from datetime import date

from pfos.domain.money import to_paise


class FormError(ValueError):
    pass


def amount(value: str, label="Amount", allow_zero=False, allow_negative=False) -> int:
    try:
        p = to_paise(value or "0")
    except ValueError:
        raise FormError(f"{label}: enter a number like 1250 or 1,250.50.") from None
    if p < 0 and not allow_negative:
        raise FormError(f"{label} can't be negative.")
    if p == 0 and not allow_zero:
        raise FormError(f"{label} must be more than zero.")
    return p


def optional_amount(value: str, label: str) -> int | None:
    return amount(value, label, allow_zero=True) if (value or "").strip() else None


def iso_date(value: str, label="Date") -> date:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        raise FormError(f"{label}: choose a valid date.") from None


def optional_int(value: str) -> int | None:
    value = (value or "").strip()
    return int(value) if value.isdigit() else None


def day_of_month(value: str, label: str) -> int | None:
    v = optional_int(value)
    if v is not None and not 1 <= v <= 31:
        raise FormError(f"{label} must be between 1 and 31.")
    return v
