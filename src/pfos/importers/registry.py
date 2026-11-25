"""Which parser reads which account's files."""

from pfos.importers.bank_pdf import BANK_PDF_PARSERS
from pfos.importers.base import ParsedStatement, ParseError
from pfos.importers.cards import CARD_PARSERS
from pfos.importers.files import PDF, OpenedFile
from pfos.importers.investments import INVESTMENT_PARSERS
from pfos.importers.pdf_text import first_page_text
from pfos.importers.tabular import parse_tabular

ALL_PDF = INVESTMENT_PARSERS + CARD_PARSERS + BANK_PDF_PARSERS
PDF_PARSERS = {p.source: p for p in ALL_PDF}
BANK_SOURCES = {"sbi_bank", "idfc_bank", "kotak_bank"}
TABULAR_OK = BANK_SOURCES | {"generic_bank"}
STRICT = {"sbi_card", "sbm_zet_card", "sbm_novio_card", "indmoney_equity", "indmoney_mf", "indmoney_us", "coindcx"}
SUPPORTED = set(PDF_PARSERS) | {"generic_bank"}
LABELS = {
    "sbi_bank": "SBI",
    "idfc_bank": "IDFC First",
    "kotak_bank": "Kotak",
    "generic_bank": "Bank (CSV/Excel)",
    "sbi_card": "SBI Card",
    "sbm_zet_card": "SBM ZET",
    "sbm_novio_card": "SBM novio",
    "indmoney_equity": "INDmoney equity",
    "indmoney_mf": "INDmoney mutual funds",
    "indmoney_us": "INDmoney US stocks",
    "coindcx": "CoinDCX",
}
LIABILITY_SOURCES = {"sbi_card", "sbm_zet_card", "sbm_novio_card"}


def is_supported(source: str) -> bool:
    return source in SUPPORTED


def detect_pdf_source(data: bytes):
    text = first_page_text(data)
    for p in ALL_PDF:
        if p.can_parse(text):
            return p.source
    return None


def _not_this_report(source, text):
    u = text.upper()
    if "HOLDING" in u and ("BO ID" in u or "DP STATEMENT" in u or "DEPOSITORY" in u or "DEMAT" in u):
        return (
            "This is the demat holdings statement: it lists quantities but no invested amounts. "
            "For Indian stocks add INDmoney's 'Transactions report' instead."
        )
    return f"This doesn't look like a {LABELS.get(source, source)} report."


def parse(source: str, opened: OpenedFile) -> ParsedStatement:
    if opened.kind == PDF:
        detected = None
        parser = PDF_PARSERS.get(source)
        text = first_page_text(opened.data)
        if parser is None or not parser.can_parse(text):
            detected = detect_pdf_source(opened.data)
        if detected and detected != source:
            raise ParseError(
                f"This looks like a {LABELS[detected]} file, not {LABELS.get(source, source)}. "
                "Add it under the right account."
            )
        if parser is None:
            raise ParseError("This account reads bank CSV/Excel files only; this PDF isn't one the app recognises.")
        if source in STRICT and not parser.can_parse(text):
            raise ParseError(_not_this_report(source, text))
        return parser.parse(opened.data)
    if source in TABULAR_OK:
        return parse_tabular(opened.kind, opened.data, source)
    if source == "indmoney_equity":
        from pfos.importers.investments import parse_equity_table
        from pfos.importers.tabular import read_rows

        return parse_equity_table(read_rows(opened.kind, opened.data))
    raise ParseError(
        f"{LABELS.get(source, source)}: please add the PDF report (CSV/Excel for this source isn't supported yet)."
    )


def owner_account_for(detected: str, accounts):
    """The account whose files are read by `detected`, if exactly one exists."""
    match = [a for a in accounts if a.source_parser == detected and not a.is_archived]
    return match[0] if len(match) == 1 else None
