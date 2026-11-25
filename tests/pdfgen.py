"""Build simple synthetic PDFs from text lines (monospace), for parser tests. No real data."""

import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def text_pdf(pages, password=None, font_size=8):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4, encrypt=password)
    for lines in pages:
        c.setFont("Courier", font_size)
        y = A4[1] - 40
        for line in lines:
            c.drawString(30, y, line)
            y -= font_size + 4
        c.showPage()
    c.save()
    return b.getvalue()
