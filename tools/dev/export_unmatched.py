"""Export the rows still waiting for their other side, plus wallet totals, for the owner to answer. Read-only.

python tools/dev/export_unmatched.py <ledger preview finance.db> <output.xlsx>
"""

from __future__ import annotations

import sqlite3
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HINT = {
    "investment, platform not recognised": "Which platform? (CoinDCX / INDmoney / other)",
    "transfer, other account not recognised": "Own account (which bank?) / person / something else",
    "not yet classified": "What is it? (income, refund, transfer, ...)",
    "card payment with no line on the card statement": "Which card was paid? (ZET / novio / other)",
}


def main(db: str, out: str) -> None:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    wb = Workbook()
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E78")

    def sheet(ws, header, rows, widths):
        ws.append(header)
        for cell in ws[1]:
            cell.font, cell.fill = head, fill
        for r in rows:
            ws.append(list(r))
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    rows = [
        (*r, HINT.get(r[5], ""), "")
        for r in c.execute("select date, description, account, amount_rupees, waiting_in, reason from v_unmatched")
    ]
    ws = wb.active
    ws.title = "Waiting rows"
    sheet(
        ws,
        [
            "Date",
            "Statement text",
            "Account",
            "₹ (+ in / − out)",
            "Waiting in",
            "Why it waits",
            "What to tell me",
            "Your answer",
        ],
        rows,
        [11, 60, 26, 14, 26, 34, 34, 30],
    )
    sheet(
        wb.create_sheet("Wallets and history"),
        ["Account", "Rows", "Net ₹", "What it means"],
        [
            (code, n, f"{v / 100:.2f}", meaning)
            for code, n, v, meaning in c.execute("""
            select la.code, count(*), sum(p.amount_paise),
              case when la.code like 'Assets:Invest:Wallet:%' then 'Money sent to the platform minus what was invested there. Compare with the cash/wallet balance the platform app shows.'
                   when la.code like 'Equity:History:%' then 'Money from before the statements start (old card bills / old buys). Expected, not an error.'
                   else 'Still waiting for an answer (first sheet).' end
            from postings p join ledger_accounts la on la.id = p.account_id
            where la.code like 'Assets:Invest:Wallet:%' or la.code like 'Equity:History:%' or la.code like 'Assets:Clearing:%'
            group by la.code order by la.code""")
        ],
        [42, 8, 16, 80],
    )
    wb.save(out)
    print(f"waiting rows: {len(rows)} -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
