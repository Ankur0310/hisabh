"""Common structures for statement parsers."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from pfos.domain.money import to_paise

MONEY_RE = re.compile(r"(?<![\w.])-?\d{1,3}(?:,\d{2,3})*(?:\.\d{1,2})|(?<![\w.])-?\d+\.\d{1,2}")


class ParseError(Exception):
    """The file could not be read as the expected statement."""


@dataclass
class ParsedRow:
    date: date
    amount_paise: int
    direction: str  # in / out
    narration: str
    balance_paise: int | None = None
    value_date: date | None = None
    reference: str = ""
    extra: dict = field(default_factory=dict)

    def to_json(self):
        return {
            "date": self.date.isoformat(),
            "value_date": self.value_date.isoformat() if self.value_date else None,
            "amount_paise": self.amount_paise,
            "direction": self.direction,
            "narration": self.narration,
            "balance_paise": self.balance_paise,
            "reference": self.reference,
            "extra": self.extra,
        }

    @classmethod
    def from_json(cls, d):
        return cls(
            date=date.fromisoformat(d["date"]),
            value_date=date.fromisoformat(d["value_date"]) if d.get("value_date") else None,
            amount_paise=d["amount_paise"],
            direction=d["direction"],
            narration=d["narration"],
            balance_paise=d.get("balance_paise"),
            reference=d.get("reference", ""),
            extra=d.get("extra") or {},
        )


@dataclass
class ParsedStatement:
    source: str
    period_from: date | None = None
    period_to: date | None = None
    opening_paise: int | None = None
    closing_paise: int | None = None
    total_debit_paise: int | None = None
    total_credit_paise: int | None = None
    rows: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)  # validation failures
    account_hint: str = ""  # e.g. last 4 digits found in the file
    liability: bool = False  # credit card: balance = outstanding (out increases it)
    kind: str = "statement"  # statement / orders / snapshot
    holdings: list = field(
        default_factory=list
    )  # snapshot reports: [{identifier, name, quantity, invested_paise, current_paise}]
    orders: list = field(
        default_factory=list
    )  # order reports: [{identifier, name, side, quantity, price, currency, amount_minor, fees_minor, order_ref, executed_at}]
    notes: list = field(default_factory=list)  # information for the owner (not problems)

    def validate(self) -> None:
        """Running balance per row + totals (BR-I6). Appends to self.errors."""
        if self.opening_paise is not None and self.kind == "statement":
            bal = self.opening_paise
            for i, r in enumerate(self.rows, 1):
                up = r.direction == ("out" if self.liability else "in")
                bal += r.amount_paise if up else -r.amount_paise
                if r.balance_paise is not None and r.balance_paise != bal:
                    self.errors.append(
                        f"Row {i} ({r.date:%d %b %Y}, ₹{r.amount_paise / 100:,.2f}): running balance "
                        f"₹{bal / 100:,.2f} but statement shows ₹{r.balance_paise / 100:,.2f}."
                    )
                    bal = r.balance_paise  # resync so one bad row doesn't cascade
            if self.closing_paise is not None and bal != self.closing_paise:
                self.errors.append(
                    f"Opening + transactions = ₹{bal / 100:,.2f}, but closing balance is "
                    f"₹{self.closing_paise / 100:,.2f}."
                )
        debit = sum(r.amount_paise for r in self.rows if r.direction == "out")
        credit = sum(r.amount_paise for r in self.rows if r.direction == "in")
        if self.total_debit_paise is not None and debit != self.total_debit_paise:
            self.errors.append(
                f"Debits add up to ₹{debit / 100:,.2f}; statement total is ₹{self.total_debit_paise / 100:,.2f}."
            )
        if self.total_credit_paise is not None and credit != self.total_credit_paise:
            self.errors.append(
                f"Credits add up to ₹{credit / 100:,.2f}; statement total is ₹{self.total_credit_paise / 100:,.2f}."
            )
        if not self.rows and not self.holdings and not self.orders:
            self.warnings.append("No transactions found in this file.")

    @property
    def ok(self) -> bool:
        return not self.errors


def money(token: str) -> int:
    """'1,90,645.90' / '727.04CR' / '12.50DR' -> signed paise."""
    t = token.strip().upper()
    sign = 1
    if t.endswith("CR"):
        t = t[:-2]
    elif t.endswith("DR"):
        t, sign = t[:-2], -1
    return sign * to_paise(t)


DATE_FORMATS = [
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%Y-%m-%d",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d-%b-%y",
    "%d %b %y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%d-%B-%Y",
]


def parse_date(text: str, formats=DATE_FORMATS) -> date:
    t = re.sub(r"\s+", " ", str(text).strip())
    t = t.split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2} \d", t) else t  # drop time
    for f in formats:
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date: {text!r}")


REF_PATTERNS = [
    re.compile(r"UPI/(?:DR|CR|DRC)/(\d{9,})"),
    re.compile(r"\bUPI-(\d{9,})"),
    re.compile(r"IMPS/(\d{9,})"),
    re.compile(r"/(\d{12})/"),
]


def extract_reference(narration: str, explicit: str = "") -> str:
    if explicit and explicit.strip() not in ("-", ""):
        return explicit.strip()
    for p in REF_PATTERNS:
        m = p.search(narration)
        if m:
            return m.group(1)
    return ""


def normalize_narration(n: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", n.upper())


def fingerprints(account_id: int, rows: list) -> list:
    """Stable per-row identity for duplicate detection (BR-I7).

    Same account + date + direction + amount + reference (or normalized narration). Identical rows on the
    same day (e.g. two ₹20 teas without references) are told apart by their order of appearance.
    """
    seen = {}
    out = []
    for r in rows:
        key = r.reference or normalize_narration(r.narration)[:80]
        base = f"{account_id}|{r.date.isoformat()}|{r.direction}|{r.amount_paise}|{key}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.append(hashlib.sha256(f"{base}|{n}".encode()).hexdigest())
    return out
