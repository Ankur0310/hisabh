"""Money helpers. All amounts are integer paise; never floats."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def to_paise(value) -> int:
    """'1,90,645.90' / '47.00' / 12.5 / Decimal -> paise (int)."""
    if isinstance(value, int):
        return value * 100
    text = str(value).strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    if text in ("", "-"):
        return 0
    try:
        d = Decimal(text)
    except InvalidOperation as e:
        raise ValueError(f"Not an amount: {value!r}") from e
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_inr(paise: int, symbol: bool = True, decimals: bool = True) -> str:
    """Indian grouping: 19064590 -> '₹1,90,645.90'."""
    negative = paise < 0
    paise = abs(paise)
    rupees, rem = divmod(paise, 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    out = s + (f".{rem:02d}" if decimals else "")
    if symbol:
        out = "₹" + out
    return ("-" if negative else "") + out
