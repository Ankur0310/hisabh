"""PDF → text lines (layout preserved), using pdfplumber."""

import io

import pdfplumber


def pdf_lines(data: bytes) -> list:
    lines = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text(layout=True) or ""
            lines.extend(l.rstrip() for l in text.split("\n"))
            lines.append("")  # page break marker
    return lines


def first_page_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return (pdf.pages[0].extract_text() or "") if pdf.pages else ""
