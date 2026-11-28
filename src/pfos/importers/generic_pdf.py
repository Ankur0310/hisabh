"""Readers for any bank or card statement PDF the app has no dedicated reader for (UCO, HDFC, a Canadian
bank...).

Bank statements: a row starts with a date; the last two amounts on the row are the transaction amount
and the running balance. The balance change gives the direction and checks every row, so a wrong
reading is reported, never silently imported.

Card statements: a row starts with a date and ends with an amount; "Cr" (or a minus sign) marks a
payment or refund. Totals printed on the statement, when found, check the sum.
"""

import re
from datetime import date, datetime

from pfos.importers.base import ParsedRow, ParsedStatement, ParseError, extract_reference, parse_date
from pfos.importers.pdf_text import pdf_lines

MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"
DATE = (
    r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"
    r"|\d{1,2}[ -]" + MON + r"[ -,]*\d{2,4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|" + MON + r"\.? \d{1,2},? \d{4})"
)
ROW_START = re.compile(
    r"^\s*(?:\d{1,4}\s+)?(?P<date>" + DATE + r")(?:\s+(?P<vdate>" + DATE + r"))?\s+(?P<rest>.*)$", re.I
)
CURRENCY = r"(?:₹|Rs\.?|INR|C\$|CA\$|US\$|\$|£|€|CAD|USD|GBP|EUR|AED|SGD)?"
AMOUNT = re.compile(
    r"^\(?" + CURRENCY + r"\s?-?" + CURRENCY + r"(?:\d{1,3}(?:,\d{2,3})+|\d+)\.\d{2}\)?(?:\s?(?:CR|DR|Cr|Dr|C|D))?$"
)
EXTRA_DATE_FORMATS = [
    "%d-%b-%Y",
    "%d %b, %Y",
    "%b %d %Y",
    "%b. %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d.%m.%y",
    "%d/%m/%Y",
]
OPENING = re.compile(r"(opening|brought forward|b/f|previous balance|balance forward|beginning balance)", re.I)
CLOSING = re.compile(r"(closing balance|ending balance|balance carried|c/f|new balance|closing bal)", re.I)
NOISE = re.compile(r"(page \d|statement of account|account number|ifsc|customer id|branch|generated on)", re.I)
STOP = re.compile(r"^\s*(total|minimum amount|amount due|summary|grand total)\b", re.I)


def amount_of(token: str) -> tuple[int, str]:
    """'1,234.56' / '₹1,23,456.00Cr' / '(45.00)' / '-$12.50' -> (minor units, 'cr'|'dr'|'')."""
    t = token.strip()
    neg = t.startswith("(") and t.endswith(")") or "-" in t[:4]
    flag = ""
    m = re.search(r"\s?(CR|DR|Cr|Dr|C|D)$", t)
    if m:
        flag = "cr" if m.group(1).upper().startswith("C") else "dr"
        t = t[: m.start()]
    digits = re.sub(r"[^\d.]", "", t)
    whole, _, frac = digits.partition(".")
    value = int(whole or 0) * 100 + int((frac + "00")[:2])
    return (-value if neg else value), flag


def _date(text: str) -> date:
    try:
        return parse_date(text)
    except ValueError:
        pass
    t = re.sub(r"\s+", " ", text.replace(".", " ").replace(",", " ")).strip()
    for f in ("%b %d %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y", "%d-%b-%y", "%d %b %y"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            continue
    raise ValueError(text)


def _tail_amounts(rest: str) -> tuple[str, list[tuple[int, str]]]:
    """Split a row's text into (words before the amounts, [amounts from left to right])."""
    toks = rest.split()
    amounts: list[tuple[int, str]] = []
    while toks:
        last = toks[-1]
        if len(toks) >= 2 and re.fullmatch(r"CR|DR|Cr|Dr", last) and AMOUNT.match(toks[-2]):
            amounts.insert(0, amount_of(toks[-2] + last))
            toks = toks[:-2]
        elif AMOUNT.match(last):
            amounts.insert(0, amount_of(last))
            toks.pop()
        elif last in ("-", "--") and amounts:
            toks.pop()  # an empty debit / credit column
        else:
            break
    return " ".join(toks), amounts


def _hint(narr: str) -> str:
    u = narr.upper()
    if re.search(r"/DR/|\bWDL\b|\bDEBIT\b|^TO |\bPURCHASE\b|\bWITHDRAW", u):
        return "out"
    if re.search(r"/CR/|\bDEP\b|\bCREDIT\b|^BY |\bDEPOSIT|\bSALARY\b|\bINTEREST\b|\bREFUND\b", u):
        return "in"
    return ""


def _rows(lines: list[str]) -> list[tuple[date, date | None, str, list[tuple[int, str]]]]:
    out = []
    i = 0
    while i < len(lines):
        m = ROW_START.match(lines[i])
        d = None
        if m:
            try:
                d = _date(m.group("date"))
            except ValueError:
                d = None
        if d is None or m is None:
            i += 1
            continue
        try:
            vd = _date(m.group("vdate")) if m.group("vdate") else None
        except ValueError:
            vd = None
        text, amounts = _tail_amounts(m.group("rest"))
        parts = [text]
        j = i + 1
        while j < len(lines) and len(parts) < 4:  # wrapped narration below the row
            nxt = lines[j]
            if (
                not nxt.strip()
                or ROW_START.match(nxt)
                or NOISE.search(nxt)
                or OPENING.search(nxt)
                or CLOSING.search(nxt)
                or STOP.search(nxt)
            ):
                break
            more, extra_amounts = _tail_amounts(nxt.strip())
            if extra_amounts and not amounts:
                amounts = extra_amounts  # the amounts sit on the wrapped line
            if more:
                parts.append(more)
            j += 1
        out.append((d, vd, " ".join(p.strip() for p in parts if p.strip()), amounts))
        i = j
    return out


PERIOD = re.compile(r"(" + DATE + r")\s*(?:to|till|until|-|–)\s*(" + DATE + r")", re.I)


def _period(lines: list[str]) -> tuple[date, date] | None:
    """The statement period printed near the top ('Statement period: 01/10/2026 to 31/10/2026')."""
    for line in lines[:40]:
        if re.search(r"period|statement|from", line, re.I) and (m := PERIOD.search(line)):
            try:
                a, b = _date(m.group(1)), _date(m.group(2))
            except ValueError:
                continue
            if a <= b:
                return a, b
    return None


def _labelled(lines: list[str], pattern: re.Pattern) -> int | None:
    for line in lines:
        if pattern.search(line):
            _, amounts = _tail_amounts(line)
            if amounts:
                value, flag = amounts[-1]
                return -abs(value) if flag == "dr" else value
    return None


class GenericBankPdf:
    source, label = "generic_bank", "Any bank (PDF)"

    def can_parse(self, text: str) -> bool:
        return False  # never claims another reader's file; used only when the account says so

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        st = ParsedStatement(source=self.source)
        raw = [r for r in _rows(lines) if len(r[3]) >= 2]
        if not raw:
            raise ParseError(
                "Couldn't find transaction rows (a date at the start, then the amount and the balance). "
                "Download the statement as CSV or Excel from net banking instead."
            )
        opening = _labelled(lines, OPENING)
        d0, _, n0, a0 = raw[0]
        amt0, bal0 = abs(a0[-2][0]), a0[-1][0]
        if opening is None:
            way = {"dr": "out", "cr": "in"}.get(a0[-2][1]) or _hint(n0) or "out"
            opening = bal0 + amt0 if way == "out" else bal0 - amt0
            st.warnings.append("Opening balance not printed; worked out from the first row.")
        st.opening_paise = opening
        prev = opening
        for d, vd, narr, amounts in raw:
            amount, balance = abs(amounts[-2][0]), amounts[-1][0]
            if amounts[-1][1] == "dr":
                balance = -abs(balance)
            diff = balance - prev
            if abs(diff) == amount:
                direction = "in" if diff > 0 else "out"
            else:
                direction = (
                    {"dr": "out", "cr": "in"}.get(amounts[-2][1]) or _hint(narr) or ("in" if diff > 0 else "out")
                )
            st.rows.append(
                ParsedRow(
                    date=d,
                    value_date=vd,
                    amount_paise=amount,
                    direction=direction,
                    narration=narr[:500],
                    balance_paise=balance,
                    reference=extract_reference(narr),
                )
            )
            prev = balance
        st.closing_paise = _labelled(lines, CLOSING)
        if st.closing_paise is None:
            st.closing_paise = st.rows[-1].balance_paise
        if st.rows[0].date > st.rows[-1].date:
            st.errors.append("Rows run newest first; this reader expects oldest first. Use the CSV or Excel download.")
        st.period_from, st.period_to = _period(lines) or (min(r.date for r in st.rows), max(r.date for r in st.rows))
        st.validate()
        return st


TOTAL_DEBIT = re.compile(r"(total (purchases|debits|spends)|purchases\s*&\s*other charges)", re.I)
TOTAL_CREDIT = re.compile(r"(total (payments|credits)|payments\s*&\s*credits)", re.I)
CARD_NOISE = re.compile(r"(total|minimum|due date|credit limit|available|reward|points|statement date)", re.I)


class GenericCardPdf:
    source, label = "generic_card", "Any credit card (PDF)"

    def can_parse(self, text: str) -> bool:
        return False

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        st = ParsedStatement(source=self.source, liability=True)
        for d, vd, narr, amounts in _rows(lines):
            if not amounts or CARD_NOISE.search(narr):
                continue
            value, flag = amounts[-1]
            direction = "in" if (flag == "cr" or value < 0) else "out"
            st.rows.append(
                ParsedRow(
                    date=d,
                    value_date=vd,
                    amount_paise=abs(value),
                    direction=direction,
                    narration=narr[:500],
                    reference=extract_reference(narr),
                )
            )
        if not st.rows:
            raise ParseError(
                "Couldn't find card transactions (a date at the start and an amount at the end of each row)."
            )
        st.total_debit_paise = _labelled(lines, TOTAL_DEBIT)
        st.total_credit_paise = _labelled(lines, TOTAL_CREDIT)
        if st.total_credit_paise is not None:
            st.total_credit_paise = abs(st.total_credit_paise)
        if st.total_debit_paise is None and st.total_credit_paise is None:
            st.warnings.append("No totals found on the statement, so the sum couldn't be checked.")
        st.period_from, st.period_to = _period(lines) or (min(r.date for r in st.rows), max(r.date for r in st.rows))
        st.rows.sort(key=lambda r: r.date)
        st.validate()
        return st
