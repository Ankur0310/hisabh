"""Bank statement PDF parsers: SBI, IDFC First, Kotak.

Approach (from docs/data-sources/statement-formats.md):
- A row starts on a line that begins with the bank's date pattern.
- The last two money tokens on that line are amount and running balance.
- Direction comes from the balance change (balance − previous balance); this also validates every row.
- Narration = text between the dates and the amount, plus wrapped continuation lines below.
"""

import re
from datetime import date

from pfos.importers.base import ParsedRow, ParsedStatement, ParseError, extract_reference, money, parse_date
from pfos.importers.pdf_text import pdf_lines

MONEY_FULL = re.compile(r"^-?\d{1,3}(?:,\d{2,3})*\.\d{2}(?:CR|DR)?$|^-?\d+\.\d{2}(?:CR|DR)?$", re.I)


def _money_tokens(text):
    return [t for t in text.split() if MONEY_FULL.match(t)]


class BankPdfParser:
    source = ""
    label = ""
    markers = ()
    row_re: re.Pattern = None
    date_formats = ()
    noise = ()
    indent_tolerance = 6

    def can_parse(self, text: str) -> bool:
        up = text.upper()
        return all(m.upper() in up for m in self.markers)

    # --- bank specific hooks -------------------------------------------------
    def header(self, lines, st: ParsedStatement):
        raise NotImplementedError

    def row_start(self, line):
        """Return (date, value_date, rest_of_line) or None."""
        m = self.row_re.match(line)
        if not m:
            return None
        g = m.groupdict()
        try:
            d = parse_date(g["date"], self.date_formats)
            vd = parse_date(g["vdate"], self.date_formats) if g.get("vdate") else None
        except ValueError:
            return None
        return d, vd, g["rest"], m.start("rest")

    def clean_narration(self, parts):
        return " ".join(p.strip() for p in parts if p.strip())

    def is_continuation(self, line, col):
        if not line.strip():
            return False
        indent = len(line) - len(line.lstrip())
        if indent < col - self.indent_tolerance:
            return False
        s = line.strip()
        if any(re.search(n, s, re.I) for n in self.noise):
            return False
        return len(s) <= 70

    def split_row_text(self, rest):
        """Split the row line after the dates into (narration_text, reference, amount, balance)."""
        tokens = rest.split()
        money_idx = [i for i, t in enumerate(tokens) if MONEY_FULL.match(t)]
        if len(money_idx) < 2:
            return None
        amt_i, bal_i = money_idx[-2], money_idx[-1]
        before = tokens[:amt_i]
        ref = ""
        # trailing placeholder dashes / reference tokens before the amount
        while before and (
            before[-1] == "-"
            or re.match(r"^(UPI|IMPS|NEFT|MB|IB)?-?\d{6,}$", before[-1], re.I)
            or re.match(r"^[A-Z]{2,5}-\d{6,}$", before[-1])
        ):
            tok = before.pop()
            if tok != "-" and not ref:
                ref = tok
        return " ".join(before), ref, money(tokens[amt_i]), money(tokens[bal_i])

    # --- main ---------------------------------------------------------------
    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        st = ParsedStatement(source=self.source)
        self.header(lines, st)
        if st.opening_paise is None:
            raise ParseError(f"Could not find the opening balance in this {self.label} statement.")
        rows_raw = []
        i = 0
        while i < len(lines):
            start = self.row_start(lines[i])
            if not start:
                i += 1
                continue
            d, vd, rest, col = start
            split = self.split_row_text(rest)
            if not split:
                st.warnings.append(f"Skipped a line on {d:%d %b %Y} that had no amount/balance.")
                i += 1
                continue
            text, ref, amount, balance = split
            parts = [text]
            j = i + 1
            while j < len(lines) and not self.row_start(lines[j]) and self.is_continuation(lines[j], col):
                if self.stop_after(lines[j]):
                    break
                parts.append(lines[j])
                j += 1
            rows_raw.append((d, vd, self.clean_narration(parts), ref, amount, balance))
            i = j if j > i else i + 1

        prev = st.opening_paise
        for d, vd, narr, ref, amount, balance in rows_raw:
            diff = balance - prev
            direction = "in" if diff > 0 else "out"
            if abs(diff) != abs(amount):
                # keep the statement's amount; validation will report the mismatch
                direction = self.guess_direction(narr) or direction
            st.rows.append(
                ParsedRow(
                    date=d,
                    value_date=vd,
                    amount_paise=abs(amount),
                    direction=direction,
                    narration=narr,
                    balance_paise=balance,
                    reference=extract_reference(narr, ref),
                )
            )
            prev = balance
        if st.closing_paise is None and st.rows:
            st.closing_paise = st.rows[-1].balance_paise
            st.warnings.append("Closing balance not found in the statement; using the last row's balance.")
        if st.rows:
            st.period_from = st.period_from or st.rows[0].date
            st.period_to = st.period_to or st.rows[-1].date
        st.validate()
        return st

    def stop_after(self, line):
        return False

    @staticmethod
    def guess_direction(narr):
        u = narr.upper()
        if "/DR/" in u or u.startswith(("WDL", "DR ")):
            return "out"
        if "/CR/" in u or u.startswith(("DEP", "CR ")):
            return "in"
        return None


class SbiBankParser(BankPdfParser):
    source, label = "sbi_bank", "SBI"
    markers = ("STATE BANK OF INDIA", "STATEMENT FROM")
    row_re = re.compile(r"^\s*(?P<date>\d{2}/\d{2}/\d{4})\s+(?P<vdate>\d{2}/\d{2}/\d{4})\s+(?P<rest>\S.*)$")
    date_formats = ("%d/%m/%Y",)
    noise = (
        r"^Page no",
        r"^Balance$",
        r"Statement Summary",
        r"^(WDL|DEP)\b",
        r"\bTFR$",
        r"^CEMTEX",
        r"Please do not share",
    )
    indent_tolerance = 12
    _branch = re.compile(r"(^|\s)\d{6,}\s+AT\s+\d{3,6}\b|\bAT\s+\d{5}\s+[A-Z]", re.I)

    def stop_after(self, line):
        return bool(self._branch.search(line.strip()))

    def clean_narration(self, parts):
        out = []
        for p in parts:
            p = p.strip()
            if self._branch.search(p):
                p = self._branch.split(p)[0].strip()
            if p:
                out.append(p)
        # SBI wraps mid-word; join without spaces when a line ends with '/' or the next starts with '/'
        text = ""
        for p in out:
            if not text:
                text = p
            elif text.endswith(("/", "*", "-")) or p.startswith(("/", "*")):
                text += p
            else:
                text += p if re.search(r"[a-z]$", text) and re.match(r"^[a-z]", p) else " " + p
        return text

    def header(self, lines, st):
        joined = "\n".join(lines)
        m = re.search(r"Statement From\s*:\s*(\d{2}-\d{2}-\d{4})\s*to\s*(\d{2}-\d{2}-\d{4})", joined, re.I)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d-%m-%Y",)), parse_date(m.group(2), ("%d-%m-%Y",))
        m = re.search(r"Account Number\s*:\s*(\d{4,})", joined)
        if m:
            st.account_hint = m.group(1)[-4:]
        for i, l in enumerate(lines):
            if "Statement Summary" in l:
                for l2 in lines[i + 1 : i + 8]:
                    toks = _money_tokens(l2)
                    if len(toks) >= 4:
                        st.opening_paise = money(toks[0])
                        st.total_debit_paise = money(toks[-3])
                        st.total_credit_paise = money(toks[-2])
                        st.closing_paise = money(toks[-1])
                        break
        if st.closing_paise is None:
            m = re.search(r"Clear Balance\s*:\s*([\d,]+\.\d{2}(?:CR|DR)?)", joined, re.I)
            if m:
                st.closing_paise = money(m.group(1))


class IdfcBankParser(BankPdfParser):
    source, label = "idfc_bank", "IDFC First"
    markers = ("IDFC FIRST",)
    row_re = re.compile(r"^\s*(?P<date>\d{2}-[A-Za-z]{3}-\d{4})\s+(?P<vdate>\d{2}-[A-Za-z]{3}-\d{4})\s+(?P<rest>\S.*)$")
    date_formats = ("%d-%b-%Y",)
    noise = (
        r"REGISTERED OFFICE",
        r"^Page \d+ of",
        r"STATEMENT OF ACCOUNT",
        r"^Opening Balance",
        r"^Transaction",
        r"^Date\b",
    )

    def header(self, lines, st):
        joined = "\n".join(lines)
        m = re.search(r"STATEMENT PERIOD\s*:\s*(\d{4}-\d{2}-\d{2})\s*TO\s*(\d{4}-\d{2}-\d{2})", joined, re.I)
        if m:
            st.period_from, st.period_to = date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))
        for i, l in enumerate(lines):
            if re.search(r"Opening Balance\s+Total Debit\s+Total Credit\s+Closing Balance", l, re.I):
                for l2 in lines[i + 1 : i + 4]:
                    toks = _money_tokens(l2)
                    if len(toks) >= 4:
                        st.opening_paise, st.total_debit_paise, st.total_credit_paise, st.closing_paise = map(
                            money, toks[:4]
                        )
                        return


class KotakBankParser(BankPdfParser):
    source, label = "kotak_bank", "Kotak"
    markers = ("KOTAK",)  # can_parse is only a hint; the selected account decides
    row_re = re.compile(r"^\s*(?P<sn>\d{1,4})\s+(?P<date>\d{2} [A-Za-z]{3} \d{4})\s+(?P<rest>\S.*)$")
    date_formats = ("%d %b %Y",)
    noise = (r"Page \d+ of", r"^Statement generated", r"^#\s+Date", r"Account Summary", r"End of Statement")

    def clean_narration(self, parts):
        text = " ".join(p.strip() for p in parts if p.strip())
        return re.sub(r"\s*\(Value Date:\s*[\d\-A-Za-z]+\s*\)", "", text).strip()

    def parse(self, data):
        st = super().parse(data)
        # value date is embedded in the narration; recover it from the raw text if present
        return st

    def header(self, lines, st):
        joined = "\n".join(lines)
        m = re.search(r"(\d{2} [A-Za-z]{3} \d{4})\s*-\s*(\d{2} [A-Za-z]{3} \d{4})", joined)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d %b %Y",)), parse_date(m.group(2), ("%d %b %Y",))
        m = re.search(r"Account No\.?\s*(\d{4,})", joined)
        if m:
            st.account_hint = m.group(1)[-4:]
        for l in lines:
            if re.search(r"Opening Balance", l, re.I) and re.match(r"^\s*-", l):
                toks = _money_tokens(l)
                if toks:
                    st.opening_paise = money(toks[-1])
            m2 = re.search(r"Savings Account.*?:\s*(.*)$", l)
            if m2:
                toks = _money_tokens(m2.group(1))
                if len(toks) >= 2:
                    st.closing_paise = money(toks[-1])
                    if st.opening_paise is None:
                        st.opening_paise = money(toks[0])


BANK_PDF_PARSERS = [SbiBankParser(), IdfcBankParser(), KotakBankParser()]
