"""Monthly budgets (BR-G1–G5). A budget applies to every month; spending includes sub-categories."""

from collections import defaultdict

from sqlalchemy import select

from pfos.db.models import Budget, Category
from pfos.domain import calculations as calc


def progress(s, txns, start, end) -> dict:
    cats = {c.id: c for c in s.scalars(select(Category))}
    totals = calc.income_and_expenses(txns, start, end)
    spent = defaultdict(int)
    for cid, amt in totals["by_category"].items():
        c = cats.get(cid)
        if not c or c.kind != "expense":
            continue
        spent[cid] += amt
        if c.parent_id:
            spent[c.parent_id] += amt
    rows = []
    for b in s.scalars(select(Budget)):
        used = totals["expenses"] if b.category_id is None else spent.get(b.category_id, 0)
        pct = (used / b.amount_paise) if b.amount_paise else 0
        rows.append(
            dict(
                budget=b,
                name="Overall" if b.category_id is None else cats[b.category_id].full_name,
                spent=used,
                left=b.amount_paise - used,
                pct=pct,
                level="over" if pct >= 1 else "warn" if pct >= 0.8 else "ok",
            )
        )
    rows.sort(key=lambda r: (r["budget"].category_id is not None, -r["pct"]))
    unbudgeted = sorted(
        (
            (cats[c].full_name, a)
            for c, a in spent.items()
            if c in cats
            and cats[c].parent_id is None
            and a > 0
            and c not in {b.category_id for b in s.scalars(select(Budget))}
        ),
        key=lambda x: -x[1],
    )
    return {"rows": rows, "expenses": totals["expenses"], "unbudgeted": unbudgeted}
