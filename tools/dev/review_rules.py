"""Review every tagging rule against the transactions it covers. Read-only.

    python tools/dev/review_rules.py <finance.db> <output.xlsx>

Writes an Excel workbook for the owner (it contains payee names and amounts, so keep it private)
and prints only counts. Checks for each learned rule:
  - contradicts you: rows you tagged yourself say something different from the rule
  - contradicts others: rows now tagged differently by another source (built-in rule, AI, small spends...)
  - wrong direction: e.g. an income rule on money going out
  - category problem: missing, wrong kind (income vs expense), hidden, or "UPI Payment"
  - dead: matches no transaction any more
Also lists how often each built-in rule fired, and the rows the AI tagged.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter, defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

IN_TYPES = {"income", "refund", "lent_repayment", "borrowed", "investment_withdrawal"}
OUT_TYPES = {"expense", "fee", "lent", "borrowed_repayment", "investment"}
CAT_TYPES = {"income": "income", "expense": "expense", "fee": "expense", "refund": "expense"}
OWNER = {"owner", "manual"}
LENDING = {"lent", "lent_repayment", "borrowed", "borrowed_repayment"}
PERSON_REVIEW_PAISE = 3000_00  # lending rules only apply from Rs 3,000 (D45), as in pfos.tagging.learned


def rupees(p: int) -> float:
    return round(p / 100, 2)


def main(db_path: str, out_path: str) -> None:
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    cats = {r["id"]: r for r in c.execute("select id, name, kind, is_hidden, parent_id from categories")}

    def cat_name(cid):
        if cid is None or cid not in cats:
            return ""
        r = cats[cid]
        p = cats.get(r["parent_id"])
        return f"{p['name']} > {r['name']}" if p else r["name"]

    rows_by_key = defaultdict(list)
    for t in c.execute(
        "select t.id, t.date, t.amount_paise, t.direction, t.txn_type, t.category_id, t.tag_source, t.counterparty_key,"
        " t.raw_narration, a.name as account, a.kind as account_kind from transactions t join accounts a on a.id = t.account_id"
    ):
        rows_by_key[(t["counterparty_key"], t["direction"])].append(t)

    rules = list(c.execute("select * from rules order by counterparty_key, direction"))
    issues = Counter()
    review, all_rules = [], []
    for r in rules:
        rows = [
            t
            for t in rows_by_key.get((r["counterparty_key"], r["direction"]), [])
            if (not r["account_kind"] or t["account_kind"] == r["account_kind"])
            and not (r["txn_type"] in LENDING and t["amount_paise"] < PERSON_REVIEW_PAISE)
        ]
        same = [t for t in rows if (t["txn_type"], t["category_id"]) == (r["txn_type"], r["category_id"])]
        owner_diff = [
            t
            for t in rows
            if t["tag_source"] in OWNER and (t["txn_type"], t["category_id"]) != (r["txn_type"], r["category_id"])
        ]
        other_diff = [
            t
            for t in rows
            if t["tag_source"] not in OWNER and (t["txn_type"], t["category_id"]) != (r["txn_type"], r["category_id"])
        ]
        problems = []
        if owner_diff:
            problems.append(
                f"contradicts you on {len(owner_diff)} row(s): you said {Counter((t['txn_type'], cat_name(t['category_id'])) for t in owner_diff).most_common(1)[0][0]}"
            )
            issues["contradicts you"] += 1
        if other_diff:
            problems.append(
                f"{len(other_diff)} row(s) now tagged differently by {', '.join(sorted({t['tag_source'] for t in other_diff}))}"
            )
            issues["contradicts other tags"] += 1
        if (r["txn_type"] in IN_TYPES and r["direction"] == "out") or (
            r["txn_type"] in OUT_TYPES and r["direction"] == "in"
        ):
            problems.append(f"'{r['txn_type']}' on money going {r['direction']}")
            issues["wrong direction"] += 1
        need = CAT_TYPES.get(r["txn_type"])
        cat = cats.get(r["category_id"])
        if need and cat is None:
            problems.append("no category")
            issues["category problem"] += 1
        elif need and cat is not None:
            if cat["kind"] != need:
                problems.append(f"{need} rule with a {cat['kind']} category")
                issues["category problem"] += 1
            if cat["is_hidden"]:
                problems.append("category is hidden")
                issues["category problem"] += 1
            if cat["name"] == "UPI Payment":
                problems.append("'UPI Payment' is a default, never a final answer")
                issues["category problem"] += 1
        if not rows:
            problems.append("matches nothing today")
            issues["matches nothing today"] += 1
        if not r["is_enabled"]:
            problems.append("disabled")
        line = [
            r["id"],
            r["counterparty_name"] or r["counterparty_key"],
            r["counterparty_key"],
            r["direction"],
            r["account_kind"] or "any",
            r["txn_type"],
            cat_name(r["category_id"]),
            len(rows),
            len(same),
            rupees(sum(t["amount_paise"] for t in rows)),
            "; ".join(problems),
            "",
        ]
        all_rules.append(line)
        if problems and problems != ["matches nothing today"]:
            review.append(line)

    builtin = Counter()
    builtin_amt = Counter()
    for t in c.execute("select note, amount_paise from transactions where tag_source = 'builtin_rule'"):
        name = (t["note"] or "").removeprefix("Rule: ") or "(unnamed)"
        builtin[name] += 1
        builtin_amt[name] += t["amount_paise"]
    ai_rows = list(
        c.execute(
            "select t.date, a.name as account, t.direction, t.amount_paise, t.txn_type, t.category_id, t.tag_confidence, t.raw_narration"
            " from transactions t join accounts a on a.id = t.account_id where t.tag_source = 'ai' order by t.amount_paise desc"
        )
    )

    wb = Workbook()
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E78")

    def sheet(ws, header, data, widths):
        ws.append(header)
        for cell in ws[1]:
            cell.font, cell.fill = head, fill
        for d in data:
            ws.append(d)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    rule_head = [
        "Rule id",
        "Payee",
        "Payee key",
        "Money",
        "Accounts",
        "Type",
        "Category",
        "Rows matched",
        "Rows agreeing",
        "Total ₹",
        "What looks wrong",
        "Your decision (keep / fix / delete)",
    ]
    widths = [8, 28, 18, 7, 10, 18, 28, 9, 9, 12, 60, 22]
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Check", "Rules"])
    for k in (
        "contradicts you",
        "contradicts other tags",
        "wrong direction",
        "category problem",
        "matches nothing today",
    ):
        ws.append([k, issues[k]])
    ws.append(["learned rules total", len(rules)])
    ws.append(["built-in rules that fired", len(builtin)])
    ws.append(["rows tagged by the AI", len(ai_rows)])
    ws.column_dimensions["A"].width = 30
    sheet(wb.create_sheet("Needs a look"), rule_head, review, widths)
    sheet(wb.create_sheet("All learned rules"), rule_head, all_rules, widths)
    sheet(
        wb.create_sheet("Built-in rules"),
        ["Built-in rule", "Rows", "Total ₹"],
        [[k, v, rupees(builtin_amt[k])] for k, v in builtin.most_common()],
        [60, 8, 14],
    )
    sheet(
        wb.create_sheet("AI-tagged rows"),
        ["Date", "Account", "Money", "₹", "Type", "Category", "Confidence", "Statement text"],
        [
            [
                r["date"],
                r["account"],
                r["direction"],
                rupees(r["amount_paise"]),
                r["txn_type"],
                cat_name(r["category_id"]),
                r["tag_confidence"],
                r["raw_narration"],
            ]
            for r in ai_rows
        ],
        [11, 18, 7, 10, 14, 26, 10, 70],
    )
    wb.save(out_path)

    print(
        f"learned rules: {len(rules)} | needing a look: {len(review)} | matching nothing today: {issues['matches nothing today']}"
    )
    for k in ("contradicts you", "contradicts other tags", "wrong direction", "category problem"):
        print(f"  {k}: {issues[k]}")
    print(f"built-in rules that fired: {len(builtin)} ({sum(builtin.values())} rows) | AI-tagged rows: {len(ai_rows)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
