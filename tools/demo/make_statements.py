"""Sample statements for an invented person, to try the app (or film it) without real data.

Riya Kapoor, Bengaluru: one savings account, three credit cards, a family member, two friends.
Every number is made up. The PDFs use the plain layout the general readers expect, so the import,
the balance checks, the Inbox questions and the shares all happen as they would on real statements.

    uv run python tools/demo/make_statements.py ~/Desktop/sample-statements
"""

import sys
from calendar import monthrange
from datetime import date
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

MONTHS = [(2026, 9), (2026, 10), (2026, 11)]


def pdf(path: Path, lines: list[str]) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    per_page = 62
    for start in range(0, len(lines), per_page):
        c.setFont("Courier", 7.5)
        y = A4[1] - 40
        for line in lines[start : start + per_page]:
            c.drawString(24, y, line)
            y -= 11.5
        c.showPage()
    c.save()


def money(paise: int) -> str:
    rupees, p = divmod(abs(paise), 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups + [tail])
    return f"{s}.{p:02d}"


def d(y: int, m: int, day: int) -> str:
    return date(y, m, day).strftime("%d/%m/%Y")


# --------------------------------------------------------------- the three cards
CARDS = {
    "HDFC Millennia card": ("HDFC BANK MILLENNIA CREDIT CARD", "4521"),
    "ICICI Amazon Pay card": ("ICICI BANK AMAZON PAY CREDIT CARD", "7710"),
    "Axis Flipkart card": ("AXIS BANK FLIPKART CREDIT CARD", "3098"),
}


def card_rows(name: str, y: int, m: int) -> list[tuple[str, str, int, bool]]:
    """(date, text, paise, is_credit) for one card and month."""
    if name == "HDFC Millennia card":
        return [
            (d(y, m, 4), "UBER INDIA TRIP BENGALURU", 64000, False),
            (d(y, m, 12), "TOIT BREWPUB INDIRANAGAR", 1600000, False),
            (d(y, m, 19), "BOOKMYSHOW MOVIES", 92000, False),
            (d(y, m, 26), "CULT FIT MEMBERSHIP", 199900, False),
        ]
    if name == "ICICI Amazon Pay card":
        return [
            (d(y, m, 6), "AMAZON PAY INDIA PVT LTD", 349900 if m != 10 else 1249900, False),
            (d(y, m, 9), "BIGBASKET SUPERMARKET", 218500, False),
            (d(y, m, 21), "ZOMATO ONLINE ORDER", 76000, False),
        ]
    return [
        (d(y, m, 8), "FLIPKART INTERNET PVT LTD", 159900, False),
        (d(y, m, 16), "HPCL PETROL PUMP KORAMANGALA", 300000, False),
        *([(d(y, m, 23), "MAKEMYTRIP FLIGHT BLR-DEL", 864000, False)] if m == 11 else []),
    ]


def card_total(name: str, y: int, m: int) -> int:
    return sum(p for _, _, p, cr in card_rows(name, y, m) if not cr)


def card_statement(name: str, y: int, m: int) -> list[str]:
    title, last4 = CARDS[name]
    prev = MONTHS[MONTHS.index((y, m)) - 1] if (y, m) != MONTHS[0] else None
    rows = list(card_rows(name, y, m))
    paid = card_total(name, *prev) if prev else 0
    if paid:
        rows.insert(0, (d(y, m, 11), "PAYMENT RECEIVED - THANK YOU", paid, True))
    rows.sort(key=lambda r: r[0][3:5] + r[0][:2])
    lines = [
        f"{title}",
        f"Card number XXXX XXXX XXXX {last4}",
        f"Statement period: {d(y, m, 1)} to {d(y, m, monthrange(y, m)[1])}",
        "Name: RIYA KAPOOR",
        "",
        "Date        Transaction details                               Amount",
    ]
    for dt, text, p, cr in rows:
        lines.append(f"{dt}  {text:<46}{money(p):>14}{' Cr' if cr else ''}")
    lines += [
        "",
        f"Total purchases                                           {money(card_total(name, y, m)):>14}",
        f"Total payments & credits                                  {money(paid):>14}",
        f"Total amount due                                          {money(card_total(name, y, m)):>14}",
    ]
    return lines


# --------------------------------------------------------------- the savings account
def bank_rows() -> list[tuple[str, str, int, bool]]:
    """(date, text, paise, is_credit), oldest first."""
    rows: list[tuple[str, str, int, bool]] = []
    for y, m in MONTHS:
        prev = MONTHS[MONTHS.index((y, m)) - 1] if (y, m) != MONTHS[0] else None
        rows += [
            (d(y, m, 1), "NEFT CR-HDFC0000240-ACME SOFTWARE PVT LTD-SALARY", 16500000, True),
            (d(y, m, 3), "UPI/DR/61000001/NOBROKER RENT/YESB/nobroker@yes", 3500000, False),
            (d(y, m, 5), "UPI/DR/61000002/INDmoney/HDFC/indmoneymf/SIP", 1500000, False),
            (d(y, m, 7), "UPI/DR/61000003/SUNITA KAPOOR/SBIN/sunita.k@oksbi", 1500000, False),
        ]
        if prev:
            rows += [
                (d(y, m, 10), "BILLPAY HDFC CREDIT CARD XX4521", card_total("HDFC Millennia card", *prev), False),
                (d(y, m, 10), "BILLDESK ICICI CREDIT CARD XX7710", card_total("ICICI Amazon Pay card", *prev), False),
                (d(y, m, 10), "AXIS BANK CARD PAYMENT XX3098", card_total("Axis Flipkart card", *prev), False),
            ]
        rows += [
            (d(y, m, 13), "UPI/CR/61000004/ROHIT VERMA/YESB/rohitv@ybl/dinner", 400000, True),
            (d(y, m, 15), "UPI/DR/61000005/SWIGGY/ICIC/upiswiggy", 64000, False),
            (d(y, m, 20), "BBPS BESCOM ELECTRICITY BILL", 184000, False),
        ]
        if (y, m) == (2026, 9):
            rows.append((d(y, m, 18), "UPI/DR/61000006/PRIYA NAIR/SBIN/priya.n@okaxis/loan", 2500000, False))
        if (y, m) == (2026, 11):
            rows.append((d(y, m, 22), "UPI/CR/61000007/PRIYA NAIR/SBIN/priya.n@okaxis/repaid", 2500000, True))
        rows.append((d(y, m, 28), "INTEREST CREDIT SB A/C", 31200 + m * 100, True))
    rows.sort(key=lambda r: (r[0][6:], r[0][3:5], r[0][:2]))
    return rows


def bank_statement() -> list[str]:
    bal = 14000000
    lines = [
        "HDFC BANK LIMITED                      STATEMENT OF ACCOUNT",
        "Account holder: RIYA KAPOOR            Account number: XXXXXXXX8812",
        "Period: 01/09/2026 to 30/11/2026       Currency: INR",
        "",
        "Date        Narration                                              Withdrawal      Deposit          Balance",
        f"            Opening Balance                                                                  {money(bal):>14}",
    ]
    for dt, text, p, cr in bank_rows():
        bal += p if cr else -p
        w, dep = ("", money(p)) if cr else (money(p), "")
        lines.append(f"{dt}  {text[:52]:<52}{w:>14}{dep:>14}{money(bal):>16}")
    lines.append(
        f"            Closing Balance                                                                  {money(bal):>14}"
    )
    return lines


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    pdf(out / "HDFC savings Sep-Nov 2026.pdf", bank_statement())
    for name in CARDS:
        for y, m in MONTHS:
            pdf(out / f"{name} {date(y, m, 1):%b %Y}.pdf", card_statement(name, y, m))
    (out / "README.txt").write_text(
        "Sample statements for Riya Kapoor (invented). In the app: tick HDFC Bank, and add the three cards\n"
        "under 'Any other account' as credit cards from statements. Add Mutual funds 4,85,000 and PPF 3,20,000\n"
        "as typed values. Then add these files to each account and import.\n"
    )
    print(f"Wrote {len(list(out.glob('*.pdf')))} PDFs to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "sample-statements").expanduser())
