"""Credit card statement parsers: SBM ZET, SBM novio, SBI Card.

Rows: purchases/debits = 'out' (outstanding goes up), payments/credits = 'in'.
Validation: opening outstanding + debits − credits = total due / outstanding.
"""

import re

from pfos.domain.money import to_paise
from pfos.importers.base import ParsedRow, ParsedStatement, ParseError, extract_reference, parse_date
from pfos.importers.pdf_text import pdf_lines

NUM = r"-?\d[\d,]*(?:\.\d+)?"


def _p(tok):
    return to_paise(tok.replace(",", ""))


def _emi_flags(narr, row: ParsedRow):
    if re.search(r"\(Pay in EMIs?\)", narr, re.I):
        row.extra["emi_conversion"] = True


class SbmZetParser:
    source, label = "sbm_zet_card", "SBM ZET"
    markers = ("ZET Credit Card Statement",)

    def can_parse(self, text):
        return "ZET" in text.upper() and "CREDIT CARD STATEMENT" in text.upper()

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        joined = "\n".join(lines)
        st = ParsedStatement(source=self.source, liability=True)
        m = re.search(r"Statement Duration\s*:\s*(\d{2}-\d{2}-\d{4})\s*to\s*(\d{2}-\d{2}-\d{4})", joined)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d-%m-%Y",)), parse_date(m.group(2), ("%d-%m-%Y",))
        m = re.search(r"Card\s*\n?\s*\d{4}X+(\d{4})", joined)
        if m:
            st.account_hint = m.group(1)
        for i, l in enumerate(lines):
            if re.search(
                r"Opening Balance\s+Purchase/Debits\s+Finance Charges\s+Payment/Credit\s+Total Amount Due", l, re.I
            ):
                for l2 in lines[i + 1 : i + 3]:
                    toks = [t for t in l2.split() if re.fullmatch(r"-?\d[\d,]*(?:\.\d+)?", t)]  # long decimals happen
                    if len(toks) >= 5:
                        st.opening_paise, deb, fin, cred, st.closing_paise = (_p(t) for t in toks[:5])
                        st.total_debit_paise, st.total_credit_paise = deb + fin, cred
                        st.extra_fin = fin
                        break
                break
        if st.opening_paise is None:
            raise ParseError("Couldn't find the calculation summary in this SBM ZET statement.")
        row_re = re.compile(r"^\s*(\d{2}-\d{2}-\d{4})\s+(.*?[A-Za-z].*?)\s+(" + NUM + r"|-)\s+(" + NUM + r"|-)\s*$")
        in_table = False
        for l in lines:
            if re.search(r"Purchase/Debit\s+Payment/Credit", l):
                in_table = True
                continue
            if re.search(r"Key Fact Statement|system generated statement|Important (Information|Messages)", l, re.I):
                in_table = False
            if not in_table:
                continue
            m = row_re.match(l)
            if not m:
                continue
            d = parse_date(m.group(1), ("%d-%m-%Y",))
            narr = " ".join(m.group(2).split())
            debit, credit = m.group(3), m.group(4)
            if debit != "-" and _p(debit):
                r = ParsedRow(d, _p(debit), "out", narr, reference=extract_reference(narr))
            elif credit != "-" and _p(credit):
                r = ParsedRow(d, _p(credit), "in", narr, reference=extract_reference(narr))
            else:
                continue
            _emi_flags(narr, r)
            st.rows.append(r)
        _finish(st)
        # The summary's Purchase/Debits may or may not include the statement-date interest lines.
        if st.errors and getattr(st, "extra_fin", 0) == 0:
            deb = sum(r.amount_paise for r in st.rows if r.direction == "out")
            if st.opening_paise + deb - st.total_credit_paise == st.closing_paise:
                st.errors = [e for e in st.errors if not e.startswith("Debits add up")]
        return st


class SbmNovioParser:
    """novio PDFs store text out of order; records are matched as patterns and checked against totals."""

    source, label = "sbm_novio_card", "SBM novio"

    def can_parse(self, text):
        return "NOVIO" in text.upper()

    def parse(self, data: bytes) -> ParsedStatement:
        import io

        import pdfplumber

        st = ParsedStatement(source=self.source, liability=True)
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            texts = [(p.extract_text() or "") for p in pdf.pages]
        full = "\n".join(texts)
        m = re.search(r"Statement Duration:\s*(\d{2}-\d{2}-\d{4})\s*to\s*(\d{2}-\d{2}-\d{4})", full)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d-%m-%Y",)), parse_date(m.group(2), ("%d-%m-%Y",))
        m = re.search(
            r"Opening Balance\s+Purchase/Debits\s+Finance Charges\s+Payment/Credit\s+Payment Due Date\s*\n\s*("
            + NUM
            + r")\s+("
            + NUM
            + r")\s+("
            + NUM
            + r")\s+("
            + NUM
            + r")",
            full,
        )
        if not m:
            raise ParseError("Couldn't find the calculation summary in this novio statement.")
        st.opening_paise, deb, fin, cred = (_p(m.group(i)) for i in range(1, 5))
        st.total_debit_paise, st.total_credit_paise = deb + fin, cred
        m2 = re.search(r"Total Amount Due\s+Minimum Amount Due\s*\n\s*\S+\s+(" + NUM + r")", full)
        st.closing_paise = _p(m2.group(1)) if m2 else st.opening_paise + deb + fin - cred
        page1 = texts[0].replace("\n", "")
        cut = max(page1.find("MITC"), page1.find("refer MITC"))
        if cut >= 0:
            page1 = page1[cut + 4 :]
        rec = re.compile(
            r"(\d{2}-\d{2}-\d{4})((?:UPI|Bill Payment|BILL PAYMENT|Payment Received|PAYMENT RECEIVED|INTEREST|FINANCE|SURCHARGE|CASHBACK|EMI|REFUND|REVERSAL)"
            r".*?[A-Za-z)/])(\d+(?:\.\d{1,2})?|-)(\d+(?:\.\d{1,2})?|-)(\d+\.\d{2})(?=\d{2}-\d{2}-\d{4}|\D|$)"
        )
        for m in rec.finditer(page1):
            d = parse_date(m.group(1), ("%d-%m-%Y",))
            narr, debit, credit = m.group(2).strip(), m.group(3), m.group(4)
            if debit != "-":
                st.rows.append(
                    ParsedRow(
                        d, _p(debit), "out", narr, reference=extract_reference(narr), extra={"reward": m.group(5)}
                    )
                )
            elif credit != "-":
                st.rows.append(
                    ParsedRow(
                        d, _p(credit), "in", narr, reference=extract_reference(narr), extra={"reward": m.group(5)}
                    )
                )
        _finish(st)
        if st.errors:
            st.notes.append(
                "This novio PDF's text is stored out of order. If the checks fail, add these few "
                "transactions by hand instead (Transactions → Add)."
            )
        return st


class SbiCardParser:
    source, label = "sbi_card", "SBI Card"

    def can_parse(self, text):
        u = text.upper()
        return "SBI CARD" in u and ("TOTAL OUTSTANDING" in u or "TRANSACTIONS FOR" in u or "STATEMENT DATE" in u)

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        joined = "\n".join(lines)
        st = ParsedStatement(source=self.source, liability=True)
        m = re.search(r"Statement Period:\s*(\d{2} [A-Za-z]{3} \d{2})\s*to\s*(\d{2} [A-Za-z]{3} \d{2})", joined)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d %b %y",)), parse_date(m.group(2), ("%d %b %y",))
        for i, l in enumerate(lines):
            if re.search(r"Previous Balance", l):
                for l2 in lines[i + 1 : i + 5]:
                    toks = re.findall(r"(\d[\d,]*\.\d{2})(\s*CR)?", l2)
                    if len(toks) >= 5:
                        prev, cred, deb, fees, out = toks[:5]
                        st.opening_paise = _p(prev[0])
                        st.total_credit_paise = _p(cred[0])
                        st.total_debit_paise = _p(deb[0]) + _p(fees[0])
                        st.closing_paise = -_p(out[0]) if out[1].strip() else _p(out[0])
                        break
                break
        if st.opening_paise is None:
            raise ParseError("Couldn't find the account summary in this SBI Card statement.")
        row_re = re.compile(r"^\s*(\d{2} [A-Za-z]{3} \d{2})\s+(.+?)\s+(\d[\d,]*\.\d{2})\s+([CDM]|EN|FP|EMD|BT|T)\s*$")
        for l in lines:
            m = row_re.match(l)
            if not m:
                continue
            d = parse_date(m.group(1), ("%d %b %y",))
            narr = " ".join(m.group(2).split())
            amt, flag = _p(m.group(3)), m.group(4)
            r = ParsedRow(
                d,
                amt,
                "in" if flag in ("C", "T") else "out",
                narr,
                reference=extract_reference(narr),
                extra={"flag": flag},
            )
            _emi_flags(narr, r)
            st.rows.append(r)
        _finish(st)
        return st


def _finish(st: ParsedStatement):
    if st.rows:
        first, last = min(r.date for r in st.rows), max(r.date for r in st.rows)
        st.period_from = min(st.period_from, first) if st.period_from else first
        st.period_to = max(st.period_to, last) if st.period_to else last
    st.validate()


CARD_PARSERS = [SbmZetParser(), SbmNovioParser(), SbiCardParser()]
