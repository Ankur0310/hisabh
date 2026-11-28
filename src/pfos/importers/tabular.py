"""Generic bank statement reader for CSV / Excel (.xlsx, .xls) / HTML-table exports.

Finds the header row by keywords, maps columns (date, narration, debit, credit or amount+Dr/Cr, balance, ref),
and builds rows. Works for most Indian bank exports; validation (running balance) catches mistakes.
"""

import csv
import io
import re
from html.parser import HTMLParser

from pfos.domain.money import to_paise
from pfos.importers.base import ParsedRow, ParsedStatement, ParseError, extract_reference, parse_date
from pfos.importers.files import CSV, HTML, XLS, XLSX

COLS = {
    "date": [
        r"^(txn |transaction |tran |posting |posted |trans\.? )?date$",
        r"^date$",
        r"txn date",
        r"transaction date",
        r"^tran date",
        r"date posted",
        r"posting date",
    ],
    "value_date": [r"value date", r"^value dt"],
    "narration": [
        r"narration",
        r"description",
        r"particulars",
        r"details",
        r"remarks",
        r"transaction remarks",
        r"^memo$",
        r"^payee",
        r"merchant",
    ],
    "ref": [r"ref", r"chq", r"cheque", r"utr"],
    "debit": [
        r"debit",
        r"withdrawal",
        r"^dr\b",
        r"withdrawal amt",
        r"debit amount",
        r"money out",
        r"paid out",
        r"^withdrawals?",
    ],
    "credit": [
        r"credit",
        r"deposit",
        r"^cr\b",
        r"deposit amt",
        r"credit amount",
        r"money in",
        r"paid in",
        r"^deposits?",
    ],
    "amount": [r"^amount", r"txn amount", r"transaction amount"],
    "drcr": [r"dr\s*/\s*cr", r"cr\s*/\s*dr", r"^type$", r"debit/credit"],
    "balance": [r"balance", r"closing bal"],
}


def _cell(v):
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        return (
            v.strftime("%Y-%m-%d %H:%M:%S") if hasattr(v, "hour") and (v.hour or v.minute) else v.strftime("%d/%m/%Y")
        )
    if isinstance(v, float) and v.is_integer():
        return str(int(v)) if abs(v) > 1e6 else f"{v:.2f}"
    return str(v).strip()


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self._row, self._cell, self._in = [], None, [], False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._in, self._cell = True, []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._in = False
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._in:
            self._cell.append(data)


def read_rows(kind: str, data: bytes) -> list:
    if kind == CSV:
        text = data.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    if kind == XLSX:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)  # read_only mode misses rows in some exports
        rows = []
        for ws in wb.worksheets:
            rows.extend([_cell(c) for c in r] for r in ws.iter_rows(values_only=True))
        return rows
    if kind == XLS:
        import xlrd

        book = xlrd.open_workbook(file_contents=data)
        rows = []
        for sh in book.sheets():
            for i in range(sh.nrows):
                out = []
                for c in sh.row(i):
                    if c.ctype == xlrd.XL_CELL_DATE:
                        out.append(xlrd.xldate.xldate_as_datetime(c.value, book.datemode).strftime("%d/%m/%Y"))
                    else:
                        out.append(_cell(c.value))
                rows.append(out)
        return rows
    if kind == HTML:
        p = _Tables()
        p.feed(data.decode("utf-8", errors="replace"))
        return p.rows
    raise ParseError("Unsupported file type.")


def _match(header: str, patterns) -> bool:
    h = header.lower().strip()
    return any(re.search(p, h) for p in patterns)


def find_header(rows):
    for i, row in enumerate(rows[:80]):
        cols = {}
        for j, h in enumerate(row):
            if not h:
                continue
            for key in ("value_date", "date", "narration", "drcr", "debit", "credit", "amount", "balance", "ref"):
                if key not in cols and _match(h, COLS[key]):
                    # 'value date' must not be taken as 'date'
                    if key == "date" and _match(h, COLS["value_date"]):
                        continue
                    cols[key] = j
                    break
        if "date" in cols and "narration" in cols and (("debit" in cols and "credit" in cols) or "amount" in cols):
            return i, cols
    raise ParseError(
        "Couldn't find the header row (needs Date, Narration/Description, and Debit/Credit or Amount columns)."
    )


def _amt(v):
    """'1,234.56' / '₹1,234.56 Dr' / '$12.50' / 'C$ 1,000' / '(45.00)' -> positive minor units."""
    v = re.sub(r"(?i)\b(cr|dr|inr|cad|usd|gbp|eur|aed|sgd)\b|[₹$£€()]|CA|US|Rs\.?", "", v or "").strip()
    v = v.replace(" ", "")
    if v in ("", "-", "0", "0.00", "0.0"):
        return 0
    return abs(to_paise(v))


def parse_tabular(kind: str, data: bytes, source: str, liability: bool = False) -> ParsedStatement:
    rows = read_rows(kind, data)
    hi, c = find_header(rows)
    st = ParsedStatement(source=source, liability=liability)
    out = []
    for r in rows[hi + 1 :]:
        if len(r) <= max(c.values()):
            r = r + [""] * (max(c.values()) + 1 - len(r))
        raw_date = r[c["date"]]
        try:
            d = parse_date(raw_date)
        except ValueError:
            continue  # totals / footer / blank lines
        narr = " ".join(r[c["narration"]].split())
        if "debit" in c and "credit" in c:
            dr, cr = _amt(r[c["debit"]]), _amt(r[c["credit"]])
            if dr and cr:
                st.warnings.append(f"Row on {d:%d %b %Y} has both debit and credit; using the difference.")
            amount, direction = (cr - dr, "in") if cr >= dr else (dr - cr, "out")
        else:
            raw = r[c["amount"]]
            amount = _amt(raw)
            flag = (r[c["drcr"]] if "drcr" in c else raw).upper()
            negative = raw.strip().startswith(("-", "(")) or "-" in raw.strip()[:3]
            if "drcr" in c:
                direction = "out" if ("DR" in flag or "D" == flag.strip() or "DEBIT" in flag) else "in"
            elif liability:  # card exports: purchases positive, payments negative (or marked Cr)
                direction = "in" if (negative or "CR" in flag) else "out"
            else:
                direction = "out" if ("DR" in flag or negative) else "in"
        if amount == 0:
            continue
        bal = None
        if "balance" in c and r[c["balance"]].strip():
            b = r[c["balance"]].strip()
            try:
                bal = _amt(b)
                if b.upper().endswith("DR") or b.startswith(("-", "(")) or "-" in b[:3]:
                    bal = -bal
            except (ValueError, ArithmeticError):
                bal = None
        vd = None
        if "value_date" in c:
            try:
                vd = parse_date(r[c["value_date"]])
            except ValueError:
                vd = None
        ref = r[c["ref"]] if "ref" in c else ""
        out.append(
            ParsedRow(
                date=d,
                value_date=vd,
                amount_paise=amount,
                direction=direction,
                narration=narr,
                balance_paise=bal,
                reference=extract_reference(narr, ref),
            )
        )
    if len(out) >= 2 and out[0].date > out[-1].date:
        out.reverse()  # newest-first exports
    st.rows = out
    if out:
        st.period_from, st.period_to = out[0].date, out[-1].date
        first = out[0]
        if first.balance_paise is not None:
            up = first.direction == ("out" if liability else "in")
            st.opening_paise = first.balance_paise - (first.amount_paise if up else -first.amount_paise)
            st.closing_paise = out[-1].balance_paise
        elif not liability:
            st.warnings.append("No balance column: opening/closing balances can't be checked for this file.")
    st.validate()
    return st
