"""Make a verification checklist (Excel) from the app's database — everything stays on this laptop.

    python3 tools/verify/make_checklist.py            # → verification/Verification-YYYY-MM-DD.xlsx

Read-only: opens a private copy of the app database; never changes the app's data.
Sheets: How to verify · Accounts · Statements · Indian stocks · Mutual funds · US stocks · Crypto ·
        Categories · AI tags to check · Monthly totals
"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

# Private data folder, same default as the app (outside the repo).
DATA_DIR = Path(os.environ.get("PFOS_DATA_DIR", Path.home() / "pfos-data")).expanduser()
DB = DATA_DIR / "finance.db"
OUT_DIR = DATA_DIR / "verification"

HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
YOU_FILL = PatternFill("solid", fgColor="FFF2CC")  # cells you fill in
OK_FILL = PatternFill("solid", fgColor="C6EFCE")
BAD_FILL = PatternFill("solid", fgColor="FFC7CE")
WRAP = Alignment(wrap_text=True, vertical="top")
INR = "₹#,##0.00;[Red]-₹#,##0.00"
USD = "$#,##0.00;[Red]-$#,##0.00"
QTY = "#,##0.######"


def rupees(p):
    return round((p or 0) / 100, 2)


def open_copy():
    """Private, consistent copy (includes data still in the WAL)."""
    tmp = Path(tempfile.mkdtemp()) / "finance.db"
    src = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    dst = sqlite3.connect(tmp)
    src.backup(dst)
    src.close()
    dst.row_factory = sqlite3.Row
    return dst, tmp.parent


def sheet(wb, title, headers, widths, you_cols=(), status_col=None, notes=None):
    ws = wb.create_sheet(title)
    r = 1
    if notes:
        for line in notes:
            ws.cell(row=r, column=1, value=line).alignment = Alignment(wrap_text=False)
            r += 1
        r += 1
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=r, column=i, value=h)
        c.font, c.fill, c.alignment = HEAD, HEAD_FILL, Alignment(wrap_text=True, vertical="center")
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = f"A{r + 1}"
    ws._hdr = r
    ws._you = you_cols
    ws._status = status_col
    return ws


def finish(ws, n_rows, choices=("✓ Correct", "✗ Wrong", "? Not sure")):
    first, last = ws._hdr + 1, ws._hdr + max(n_rows, 1)
    for col in ws._you:
        L = get_column_letter(col)
        for r in range(first, last + 1):
            ws[f"{L}{r}"].fill = YOU_FILL
    if ws._status:
        L = get_column_letter(ws._status)
        dv = DataValidation(type="list", formula1='"' + ",".join(choices) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{L}{first}:{L}{last}")
        rng = f"{L}{first}:{L}{last}"
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'LEFT({L}{first},1)="✓"'], fill=OK_FILL))
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'LEFT({L}{first},1)="✗"'], fill=BAD_FILL))
    ws.auto_filter.ref = f"A{ws._hdr}:{get_column_letter(ws.max_column)}{last}"


def diff_format(ws, col_letter, first, last):
    rng = f"{col_letter}{first}:{col_letter}{last}"
    ws.conditional_formatting.add(rng, CellIsRule(operator="between", formula=["-0.5", "0.5"], fill=OK_FILL))
    ws.conditional_formatting.add(rng, CellIsRule(operator="notBetween", formula=["-0.5", "0.5"], fill=BAD_FILL))


def balance(db, acct, upto=None):
    q = (
        "select coalesce(sum(case when direction='in' then amount_paise else -amount_paise end),0) "
        "from transactions where account_id=?"
    )
    args = [acct["id"]]
    if upto:
        q += " and date<=?"
        args.append(upto)
    flow = db.execute(q, args).fetchone()[0]
    if acct["kind"] == "credit_card":  # card balance = what you owe
        return acct["opening_balance_paise"] - flow
    return acct["opening_balance_paise"] + flow


def positions(orders, scale, isin=False):
    """Average-cost method: what you still hold and what it cost (invested amount, PRD rule).
    isin=True: group by the first 11 characters (PDF reports sometimes clip the last ISIN digit)."""
    pos = defaultdict(lambda: {"name": "", "qty": 0.0, "cost": 0.0, "buys": 0, "sells": 0, "first": None})
    for o in sorted(orders, key=lambda o: (o["executed_at"], o["id"])):
        p = pos[o["identifier"][:11] if isin else o["identifier"]]
        if len(o["name"] or "") > len(p["name"]):
            p["name"] = o["name"]
        q = float(o["quantity"] or 0)
        amt = (o["amount_minor"] or 0) / scale
        p["first"] = p["first"] or o["executed_at"]
        if o["side"] == "buy":
            p["qty"] += q
            p["cost"] += amt
            p["buys"] += 1
        else:
            avg = p["cost"] / p["qty"] if p["qty"] > 1e-12 else 0
            p["cost"] -= avg * min(q, p["qty"])
            p["qty"] -= q
            p["sells"] += 1
        if abs(p["qty"]) < 1e-9:
            p["qty"], p["cost"] = 0.0, 0.0
    return pos


def main():
    if not DB.exists():
        sys.exit(f"No database at {DB}")
    db, tmpdir = open_copy()
    today = date.today()
    accts = {a["id"]: a for a in db.execute("select * from accounts order by sort_order, id")}
    by_name = {a["name"]: a for a in accts.values()}
    cats = {c["id"]: c for c in db.execute("select * from categories")}

    def cat_name(cid):
        c = cats.get(cid)
        if not c:
            return ""
        p = cats.get(c["parent_id"])
        return f"{p['name']} › {c['name']}" if p else c["name"]

    files = list(db.execute("select * from import_files where status='committed' order by account_id, period_from"))
    wb = Workbook()
    wb.remove(wb.active)

    # ---------- How to verify ----------
    ws = wb.create_sheet("How to verify")
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 110
    lines = [
        (
            "",
            f"Personal Finance OS — verification checklist · made {today:%d %b %Y} from your app's data (stays on this laptop)",
        ),
        ("", "Yellow cells are for you. Pick ✓ / ✗ / ? in the Status column. Green = matches, red = look at it."),
        ("", ""),
        (
            "1",
            "Accounts sheet — open each bank / card app (or the latest statement) and type today's balance in 'Your app shows now'. "
            "The Difference turns green when it matches. Cards: type 'used' amount; a minus in the app means credit (you paid extra). "
            "Unbilled spends after the last statement make the card app higher — that's expected.",
        ),
        (
            "2",
            "Statements sheet — already checked by the app: each statement's closing balance vs the app on that date. "
            "Every row should say ✓ Match. Nothing for you to type unless one says ✗.",
        ),
        (
            "3",
            "Indian stocks — in INDmoney › Indian stocks › each holding, type Quantity and Invested amount (not current value).",
        ),
        (
            "4",
            "Mutual funds — INDmoney › Mutual funds › each fund: Units and Invested amount. App figures come from the 22 Nov holdings report.",
        ),
        (
            "5",
            "US stocks — INDmoney › US stocks › each stock: Quantity and Invested ($). Then the rupee total you've sent to US stocks.",
        ),
        ("6", "Crypto — CoinDCX › Portfolio › each coin: Quantity and Invested (₹)."),
        (
            "7",
            "Categories — for each category, glance at the top payees and the total. Mark ✗ if a payee doesn't belong there.",
        ),
        (
            "8",
            "AI tags to check — every AI-tagged transaction ₹500+ or outside 'UPI Payment'. Mark ✓ or ✗ and write what it should be.",
        ),
        (
            "9",
            "Monthly totals — do income / spending / investing look like your real months? Odd months usually mean a wrong tag.",
        ),
        ("", ""),
        (
            "",
            "Then fix any ✗ in the app (Transactions › edit, tick 'Remember for similar' so it never happens again), "
            "or send me the sheet and I'll fix the rules.",
        ),
        ("", ""),
        (
            "",
            "Known limits (V0): investments are at invested amount, not current value · Indian stocks bought before Apr 2025 "
            "aren't in your reports, so quantities can be lower than INDmoney · US report has no trade day (dated to the 1st) · "
            "SBM FD amounts must be entered by you (Accounts).",
        ),
    ]
    for i, (a, b) in enumerate(lines, 1):
        ws.cell(row=i, column=1, value=a).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=b)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws["B1"].font = Font(bold=True, size=13)

    # ---------- Accounts ----------
    ws = sheet(
        wb,
        "Accounts",
        [
            "Account",
            "Type",
            "Data from",
            "Data to",
            "Last statement date",
            "Statement closing ₹",
            "App on that date ₹",
            "Statement match",
            "App balance now ₹",
            "Your app shows now ₹",
            "Difference ₹",
            "Status",
            "Notes",
        ],
        [26, 12, 12, 12, 14, 16, 16, 12, 16, 18, 14, 13, 40],
        you_cols=(10, 12, 13),
        status_col=12,
    )
    r = ws._hdr
    for a in accts.values():
        r += 1
        af = [f for f in files if f["account_id"] == a["id"] and f["period_from"]]
        last_stmt = None
        for f in af:
            if f["closing_paise"] is not None and f["period_to"]:
                if not last_stmt or f["period_to"] > last_stmt["period_to"]:
                    last_stmt = f
        app_then = balance(db, a, last_stmt["period_to"]) if last_stmt else None
        match = ("✓ Match" if app_then == last_stmt["closing_paise"] else "✗ Off") if last_stmt else ""
        note = ""
        if a["kind"] == "fd" and not a["opening_balance_paise"]:
            note = "FD amount not entered yet (Accounts › edit)"
        elif a["kind"] == "credit_card":
            now = balance(db, a)
            note = (
                (f"₹{rupees(-now):,.2f} CREDIT on card (you paid extra) — not a loss. " if now < 0 else "")
                + "Owed as of last statement + bill payments since. Your card app also includes spends after the "
                "statement (unbilled) — those come with the next statement."
            )
        elif a["kind"] in ("investment", "crypto"):
            note = "Invested amount (₹ put in − taken out), not current value"
        ws.append(
            [
                a["name"],
                a["kind"],
                min((f["period_from"] for f in af), default=None),
                max((f["period_to"] or f["period_from"] for f in af), default=None),
                last_stmt["period_to"] if last_stmt else None,
                rupees(last_stmt["closing_paise"]) if last_stmt else None,
                rupees(app_then) if app_then is not None else None,
                match,
                rupees(balance(db, a)),
                None,
                f'=IF(J{r}="","",J{r}-I{r})',
                None,
                note,
            ]
        )
        for col in (6, 7, 9, 10, 11):
            ws.cell(row=r, column=col).number_format = INR
    diff_format(ws, "K", ws._hdr + 1, r)
    finish(ws, r - ws._hdr)

    # ---------- Statements ----------
    ws = sheet(
        wb,
        "Statements",
        [
            "Account",
            "File",
            "Period from",
            "Period to",
            "Opening ₹",
            "Closing ₹",
            "App at period end ₹",
            "Check",
            "Rows",
        ],
        [24, 50, 12, 12, 16, 16, 18, 10, 8],
    )
    r = ws._hdr
    for f in files:
        a = accts[f["account_id"]]
        kind = json.loads(f["extra_json"] or "{}").get("kind", "statement")
        app_end = balance(db, a, f["period_to"]) if f["period_to"] and f["closing_paise"] is not None else None
        chk = ""
        if app_end is not None and kind != "orders":
            chk = "✓ Match" if app_end == f["closing_paise"] else "✗ Off"
        elif kind == "orders":
            chk = "orders"
        r += 1
        ws.append(
            [
                a["name"],
                f["original_name"],
                f["period_from"],
                f["period_to"],
                rupees(f["opening_paise"]) if f["opening_paise"] is not None else None,
                rupees(f["closing_paise"]) if f["closing_paise"] is not None else None,
                rupees(app_end) if app_end is not None else None,
                chk,
                f["n_rows"],
            ]
        )
        for col in (5, 6, 7):
            ws.cell(row=r, column=col).number_format = INR
    ws.conditional_formatting.add(
        f"H{ws._hdr + 1}:H{r}", FormulaRule(formula=[f'LEFT(H{ws._hdr + 1},1)="✓"'], fill=OK_FILL)
    )
    ws.conditional_formatting.add(
        f"H{ws._hdr + 1}:H{r}", FormulaRule(formula=[f'LEFT(H{ws._hdr + 1},1)="✗"'], fill=BAD_FILL)
    )
    finish(ws, r - ws._hdr)

    # ---------- investments from orders ----------
    def orders_sheet(title, acct_name, cur, scale, fmt, notes, isin=False):
        a = by_name.get(acct_name)
        orders = list(db.execute("select * from investment_orders where account_id=?", (a["id"],))) if a else []
        pos = positions(orders, scale, isin)
        ws = sheet(
            wb,
            title,
            [
                "Holding",
                "Code / ISIN",
                "First order",
                "Buys",
                "Sells",
                "App quantity",
                f"App invested {cur}",
                "INDmoney / CoinDCX quantity",
                f"Their invested {cur}",
                "Qty difference",
                f"Invested difference {cur}",
                "Status",
                "Notes",
            ],
            [34, 16, 12, 6, 6, 14, 16, 16, 16, 12, 16, 13, 36],
            you_cols=(8, 9, 12, 13),
            status_col=12,
            notes=notes,
        )
        r = ws._hdr
        rows = sorted(pos.items(), key=lambda kv: (-(kv[1]["qty"] > 1e-9), -kv[1]["cost"]))
        for ident, p in rows:
            r += 1
            ws.append(
                [
                    p["name"],
                    ident,
                    p["first"],
                    p["buys"],
                    p["sells"],
                    round(p["qty"], 6),
                    round(p["cost"], 2),
                    None,
                    None,
                    f'=IF(H{r}="","",H{r}-F{r})',
                    f'=IF(I{r}="","",I{r}-G{r})',
                    None,
                    "" if p["qty"] > 1e-9 else "Fully sold — should not appear in their app",
                ]
            )
            ws.cell(row=r, column=6).number_format = QTY
            ws.cell(row=r, column=8).number_format = QTY
            for col in (7, 9, 11):
                ws.cell(row=r, column=col).number_format = fmt
        r += 1
        ws.cell(row=r, column=1, value="TOTAL (still held)").font = Font(bold=True)
        ws.cell(
            row=r, column=7, value=f'=SUMIF(F{ws._hdr + 1}:F{r - 1},">0",G{ws._hdr + 1}:G{r - 1})'
        ).number_format = fmt
        ws.cell(row=r, column=9, value=f"=SUM(I{ws._hdr + 1}:I{r - 1})").number_format = fmt
        diff_format(ws, "K", ws._hdr + 1, r - 1)
        finish(ws, r - ws._hdr - 1)
        return ws, r

    a_in = by_name.get("INDmoney Indian stocks")
    orders_sheet(
        "Indian stocks",
        "INDmoney Indian stocks",
        "₹",
        100,
        INR,
        [
            f"From your INDmoney transaction reports (Apr 2025 → now). App account invested balance: "
            f"₹{rupees(balance(db, a_in)):,.2f}."
            if a_in
            else "",
            "Holdings bought before Apr 2025 aren't in these reports — their quantity will be lower here than in INDmoney.",
        ],
        isin=True,
    )
    a_us = by_name.get("INDmoney US stocks")
    ws, r = orders_sheet(
        "US stocks",
        "INDmoney US stocks",
        "$",
        100,
        USD,
        [
            "From your INDmoney US reports (in dollars). Months with no report: orders missing here.",
            f"Rupees you sent to US stocks (bank payments to indmoney.s, mirrored): ₹{rupees(balance(db, a_us)):,.2f} — "
            "compare with INDmoney › US stocks › total invested (₹) below."
            if a_us
            else "",
        ],
    )
    r += 2
    ws.cell(row=r, column=1, value="Rupees sent to US stocks (app)").font = Font(bold=True)
    ws.cell(row=r, column=7, value=rupees(balance(db, a_us)) if a_us else None).number_format = INR
    ws.cell(row=r, column=8, value="INDmoney invested ₹ →")
    ws.cell(row=r, column=9).fill = YOU_FILL
    ws.cell(row=r, column=9).number_format = INR
    ws.cell(row=r, column=11, value=f'=IF(I{r}="","",I{r}-G{r})').number_format = INR
    orders_sheet("Crypto", "CoinDCX", "₹", 100, INR, ["From your CoinDCX order reports."])

    # ---------- Mutual funds ----------
    a_mf = by_name.get("INDmoney Mutual funds")
    hold = (
        list(db.execute("select * from holdings where account_id=? order by invested_paise desc", (a_mf["id"],)))
        if a_mf
        else []
    )
    ws = sheet(
        wb,
        "Mutual funds",
        [
            "Fund",
            "ISIN",
            "As of",
            "App units",
            "App invested ₹",
            "Current value ₹ (report)",
            "INDmoney units",
            "INDmoney invested ₹",
            "Units difference",
            "Invested difference ₹",
            "Status",
            "Notes",
        ],
        [42, 15, 11, 12, 16, 18, 14, 16, 12, 16, 13, 30],
        you_cols=(7, 8, 11, 12),
        status_col=11,
        notes=[
            f"From the latest INDmoney holdings report. App account invested balance: "
            f"₹{rupees(balance(db, a_mf)):,.2f}."
            if a_mf
            else ""
        ],
    )
    r = ws._hdr
    for h in hold:
        r += 1
        ws.append(
            [
                h["name"],
                h["identifier"],
                h["as_of"],
                float(h["quantity"] or 0),
                rupees(h["invested_paise"]),
                rupees(h["current_paise"]) if h["current_paise"] is not None else None,
                None,
                None,
                f'=IF(G{r}="","",G{r}-D{r})',
                f'=IF(H{r}="","",H{r}-E{r})',
                None,
                None,
            ]
        )
        for col in (5, 6, 8, 10):
            ws.cell(row=r, column=col).number_format = INR
        ws.cell(row=r, column=4).number_format = QTY
    r += 1
    ws.cell(row=r, column=1, value="TOTAL").font = Font(bold=True)
    for col in (5, 6, 8):
        L = get_column_letter(col)
        ws.cell(row=r, column=col, value=f"=SUM({L}{ws._hdr + 1}:{L}{r - 1})").number_format = INR
    diff_format(ws, "J", ws._hdr + 1, r - 1)
    finish(ws, r - ws._hdr - 1)

    # ---------- Categories ----------
    txns = list(db.execute("select * from transactions where transfer_group_id is null"))
    spend = [t for t in txns if t["txn_type"] in ("expense", "fee", "refund", "income")]
    groups = defaultdict(list)
    for t in spend:
        groups[
            (t["txn_type"] if t["txn_type"] != "refund" else "expense", cat_name(t["category_id"]) or "(no category)")
        ].append(t)
    ws = sheet(
        wb,
        "Categories",
        [
            "Kind",
            "Category",
            "Transactions",
            "Total ₹ (refunds subtracted)",
            "By rules",
            "By AI",
            "By you",
            "Top payees (₹)",
            "Status",
            "What's wrong",
        ],
        [9, 30, 12, 18, 9, 8, 8, 90, 13, 40],
        you_cols=(9, 10),
        status_col=9,
        notes=["All imported history. Transfers, investments and lending are not categories, so they're not here."],
    )
    r = ws._hdr
    for (kind, name), ts in sorted(
        groups.items(), key=lambda kv: (kv[0][0] != "income", -sum(t["amount_paise"] for t in kv[1]))
    ):
        tot = sum((-t["amount_paise"] if t["txn_type"] == "refund" else t["amount_paise"]) for t in ts)
        payees = defaultdict(int)
        for t in ts:
            nm = (t["counterparty_name"] or "").strip()
            payees[nm if len(nm) >= 3 else (t["raw_narration"] or "")[:32].strip()] += t["amount_paise"]
        top = ", ".join(f"{k} {rupees(v):,.0f}" for k, v in sorted(payees.items(), key=lambda kv: -kv[1])[:8])
        src = defaultdict(int)
        for t in ts:
            s = t["tag_source"] or "none"
            src["you" if s in ("owner", "manual", "learned_rule") else "ai" if s == "ai" else "rule"] += 1
        r += 1
        ws.append([kind, name, len(ts), rupees(tot), src["rule"], src["ai"], src["you"], top, None, None])
        ws.cell(row=r, column=4).number_format = INR
        ws.cell(row=r, column=8).alignment = WRAP
    finish(ws, r - ws._hdr)

    # ---------- AI tags to check ----------
    ai_rows = [
        t
        for t in txns
        if t["tag_source"] == "ai" and (cat_name(t["category_id"]) != "UPI Payment" or t["amount_paise"] >= 500_00)
    ]
    ai_rows.sort(key=lambda t: -t["amount_paise"])
    ws = sheet(
        wb,
        "AI tags to check",
        [
            "Date",
            "Account",
            "Money",
            "Amount ₹",
            "Statement text",
            "AI type",
            "AI category",
            "AI sure",
            "Status",
            "Should be",
        ],
        [11, 20, 7, 13, 60, 12, 28, 8, 13, 30],
        you_cols=(9, 10),
        status_col=9,
        notes=[f"{len(ai_rows)} AI-tagged transactions worth a look (₹500+ or not 'UPI Payment'). Biggest first."],
    )
    r = ws._hdr
    for t in ai_rows:
        r += 1
        ws.append(
            [
                t["date"],
                accts[t["account_id"]]["name"],
                t["direction"],
                rupees(t["amount_paise"]),
                t["raw_narration"][:120],
                t["txn_type"],
                cat_name(t["category_id"]),
                f"{round((t['tag_confidence'] or 0) * 100)}%",
                None,
                None,
            ]
        )
        ws.cell(row=r, column=4).number_format = INR
    finish(ws, r - ws._hdr)

    # ---------- Adjustments (not from a statement) ----------
    labels = {
        "us_value": "US: $ cost × ₹/$ rate — PLUG for money sent from banks not in the app",
        "reconcile": "Match platform value — PLUG you typed",
        "booked_gain": "Profit/loss on sales — CALCULATED from your sell orders",
        "card_mirror": "Card bill paid after last statement — from your bank row",
        "us_mirror": "Bank ↔ US platform — from your bank row",
        "ipo_mirror": "IPO paid from bank — from your bank row",
        "bond_mirror": "Bank → Bonds & MLDs — from your bank row",
    }
    adj = list(
        db.execute(
            "select * from transactions where tag_source in (%s) order by tag_source, date"
            % ",".join("?" * len(labels)),
            list(labels),
        )
    )
    snaps = list(db.execute("select * from transactions where raw_narration like 'Holdings snapshot%' order by date"))
    ws = sheet(
        wb,
        "Adjustments",
        ["What", "Account", "Date", "Money", "Amount ₹", "Text", "Is it real?"],
        [52, 22, 11, 7, 14, 60, 30],
        notes=[
            "Every amount the app created itself (not a line in a bank / card / platform statement).",
            "PLUG = makes the total match but the app can't show where the money came from. "
            "CALCULATED / from your bank row = derived from real data.",
        ],
    )
    r = ws._hdr
    for t in adj + snaps:
        what = labels.get(t["tag_source"], "MF snapshot change — CALCULATED from two holdings reports")
        r += 1
        ws.append(
            [
                what,
                accts[t["account_id"]]["name"],
                t["date"],
                t["direction"],
                rupees(t["amount_paise"]),
                (t["raw_narration"] or "")[:110],
                "PLUG" if "PLUG" in what else "Derived from data",
            ]
        )
        ws.cell(row=r, column=5).number_format = INR
        if "PLUG" in what:
            for col in range(1, 8):
                ws.cell(row=r, column=col).fill = BAD_FILL
    finish(ws, r - ws._hdr)

    # ---------- Monthly totals ----------
    months = defaultdict(lambda: defaultdict(int))
    for t in txns:
        m = t["date"][:7]
        tt = t["txn_type"]
        a = t["amount_paise"]
        if tt == "income":
            months[m]["income"] += a
        elif tt in ("expense", "fee"):
            months[m]["spend"] += a
        elif tt == "refund":
            months[m]["spend"] -= a
        elif tt == "investment" and accts[t["account_id"]]["kind"] not in ("investment", "crypto"):
            months[m]["invest"] += a
        elif tt == "investment_withdrawal" and accts[t["account_id"]]["kind"] not in ("investment", "crypto"):
            months[m]["invest"] -= a
        elif tt == "unclassified":
            months[m]["unclassified"] += a
    ws = sheet(
        wb,
        "Monthly totals",
        [
            "Month",
            "Income ₹",
            "Spending ₹",
            "Invested from bank ₹",
            "Not yet classified ₹",
            "Saved ₹ (income − spending)",
            "Looks right?",
            "Notes",
        ],
        [10, 16, 16, 18, 18, 20, 13, 40],
        you_cols=(7, 8),
        status_col=7,
        notes=[
            "Income and spending exclude transfers between your accounts. 'Invested' = money that left your banks for investments."
        ],
    )
    r = ws._hdr
    for m in sorted(months):
        v = months[m]
        r += 1
        ws.append(
            [
                m,
                rupees(v["income"]),
                rupees(v["spend"]),
                rupees(v["invest"]),
                rupees(v["unclassified"]),
                f"=B{r}-C{r}",
                None,
                None,
            ]
        )
        for col in range(2, 7):
            ws.cell(row=r, column=col).number_format = INR
    finish(ws, r - ws._hdr, choices=("✓ Looks right", "✗ Looks wrong", "? Not sure"))

    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / f"Verification-{today:%Y-%m-%d}.xlsx"
    wb.save(out)
    db.close()
    shutil.rmtree(tmpdir, ignore_errors=True)
    print(out)


if __name__ == "__main__":
    main()
