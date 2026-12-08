"""Read an adviser's financial-planning workbook (the common Indian template: Client Profile, Pre/Post Retirement
Cashflows, a growth chart per kind of investment, HLV) into the plan's inputs (pfos.services.fplan).

Cells are found by their labels, not fixed positions, so a template with rows added or moved still reads.
Only the numbers the plan needs are taken; the workbook itself is not kept.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime

from pfos.services import fplan


class NotAPlan(Exception):
    pass


def _norm(x) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip().lower()


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _find(ws, text: str, cols: str | None = None) -> tuple[int, int] | None:
    """(row, column) of the first cell whose text starts with `text`."""
    want = _norm(text)
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and _norm(c.value).startswith(want):
                if cols is None or c.column_letter in cols:
                    return c.row, c.column
    return None


def _cell(ws, r: int, c: int):
    return ws.cell(row=r, column=c).value


INSTRUMENTS = (
    (r"cash|bank", "cash"),
    (r"equity mf|mutual", "equity_mf"),
    (r"direct equity|shares|stock(?!s? us)", "direct_equity"),
    (r"international|esop|rsu|us stock", "intl_equity"),
    (r"gold|silver|sgb", "gold"),
    (r"crypto", "crypto"),
    (r"epf|ppf|vpf|nps|fixed dep|fd|bond|debt", "debt"),
)


def _instrument(name: str) -> str | None:
    n = _norm(name)
    if "expected corpus" in n:
        return None
    for rx, k in INSTRUMENTS:
        if re.search(rx, n):
            return k
    return None


def _every(freq: str) -> int:
    f = _norm(freq)
    if "one" in f or not f:
        return 0
    if "alternate" in f:
        return 2
    m = re.search(r"(\d+)", f)
    return int(m.group(1)) if m else 1


def read(data: bytes, filename: str = "") -> dict:
    """The plan's inputs from the workbook. Raises NotAPlan if it isn't one."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception:  # noqa: BLE001
        raise NotAPlan("This isn't an Excel file the app can open.") from None
    names = {_norm(n): n for n in wb.sheetnames}
    if "client profile" not in names:
        raise NotAPlan("This workbook has no “Client Profile” sheet, so it doesn't look like a financial plan.")
    cp = wb[names["client profile"]]
    p = fplan.defaults()
    p["source"] = f"Adviser's plan{f' ({filename})' if filename else ''}"

    # you: date of birth, retirement age
    hit = _find(cp, "self", cols="B")
    if hit:
        dob = _cell(cp, hit[0], hit[1] + 1)
        if isinstance(dob, datetime | date):
            p["dob"] = (dob.date() if isinstance(dob, datetime) else dob).isoformat()
    hit = _find(cp, "preferred retirement age")
    if hit:
        for c in range(hit[1] + 1, hit[1] + 6):
            v = _cell(cp, hit[0], c)
            if isinstance(v, int | float) and 30 <= v <= 80:
                p["retire_age"] = int(v)
                break

    # goals
    hit = _find(cp, "goal analysis")
    if hit:
        r = hit[0] + 2
        while r < hit[0] + 40:
            name = _cell(cp, r, 1)
            if not name or _norm(name).startswith("current financial"):
                break
            year, cost = _cell(cp, r, 3), _num(_cell(cp, r, 5))
            if isinstance(year, int | float) and cost > 0 and _norm(name) != "retirement":
                p["goals"].append(
                    {
                        "name": str(name).strip(),
                        "year": int(year),
                        "cost": cost,
                        "inflation": _num(_cell(cp, r, 6)) or 0.06,
                        "every": _every(str(_cell(cp, r, 2) or "")),
                    }
                )
            r += 1

    # what you hold now, and the monthly contributions written next to it
    hit = _find(cp, "current financial assets")
    sip_written: dict[str, float] = {}
    if hit:
        r = hit[0] + 2
        while r < hit[0] + 40:
            name = _cell(cp, r, 1)
            if not name or _norm(name).startswith("total"):
                break
            k = _instrument(str(name))
            if k:
                p["classes"][k]["current"] += _num(_cell(cp, r, 5))
                sip_written[k] = sip_written.get(k, 0) + _num(_cell(cp, r, 6))
            r += 1

    # cash in and out
    hit = _find(cp, "cash inflows")
    if hit:
        head = hit[0] + 1
        r = head + 1
        while r < head + 40:
            name = _norm(_cell(cp, r, 1))
            if not name or name.startswith("total"):
                break
            monthly = _num(_cell(cp, r, 3)) + _num(_cell(cp, r, 4))
            if "salary" in name and monthly:
                p["income"]["monthly"] += monthly
                p["income"]["growth"] = _num(_cell(cp, r, 5)) or p["income"]["growth"]
            elif monthly:
                yearly = "year" in _norm(_cell(cp, r, 2))
                p["income"]["bonus_yearly"] += monthly if yearly else monthly * 12
            r += 1
        out_col = hit[1] + 6  # the outflows table sits to the right: particulars, frequency, …, annual value
        r = head + 1
        while r < head + 40:
            name = _cell(cp, r, out_col)
            if not name or _norm(name).startswith("total"):
                break
            annual = _num(_cell(cp, r, out_col + 6))
            if annual > 0:
                p["expenses"].append(
                    {"name": str(name).strip(), "monthly": annual / 12, "inflation": _num(_cell(cp, r, out_col + 5))}
                )
            r += 1

    # insurance: health and life cover
    hit = _find(cp, "insurance details")
    if hit:
        r = hit[0] + 2
        sa = _find(cp, "sum assured")
        col = sa[1] if sa else 8
        while r < hit[0] + 20:
            name = _norm(_cell(cp, r, 1))
            if not name or name.startswith("total"):
                break
            cover = _num(_cell(cp, r, col))
            if "health" in name:
                p["insurance"]["health_cover"] += cover
            elif "life" in name or name == "lic":
                p["insurance"]["life_cover"] += cover
            r += 1
    hit = _find(cp, "outstanding loan amount")
    if hit:
        for r in range(hit[0] + 1, hit[0] + 8):
            if _norm(_cell(cp, r, 1)) == "" and _num(_cell(cp, r, hit[1])):
                p["loans"] = _num(_cell(cp, r, hit[1]))

    _sips(wb, names, p, sip_written)
    _returns(wb, names, p)
    return p


def _sips(wb, names: dict, p: dict, written: dict) -> None:
    """Monthly SIP per kind and its yearly step-up, from the pre-retirement plan (else the profile's numbers)."""
    for k, v in written.items():
        p["classes"][k]["sip"] = v
    ws = wb[names["pre retirement cashflows"]] if "pre retirement cashflows" in names else None
    if ws is None:
        return
    head = _find(ws, "year", cols="A")
    if not head:
        return
    hr = head[0]
    cols: dict[str, list[int]] = {}
    for c in range(1, ws.max_column + 1):
        label = _norm(_cell(ws, hr, c))
        k = (
            "equity_mf"
            if "systematic investment" in label
            else "intl_equity"
            if "esop" in label
            else "direct_equity"
            if "direct equity" in label
            else "gold"
            if "gold" in label
            else "crypto"
            if label == "crypto"
            else None
        )
        if k:
            cols.setdefault(k, []).append(c)
    for k, cs in cols.items():
        monthly = None
        if len(cs) > 1:  # the sheet's own monthly column
            monthly = _num(_cell(ws, hr + 1, cs[-1])) or None
        first, second, third = (_num(_cell(ws, hr + i, cs[0])) for i in (1, 2, 3))
        step = third / second - 1 if second and third else 0.0
        if monthly is None:
            if first and (not second or 0.9 <= second / first <= 1.6):
                monthly = first / 12  # the first row is a whole year
            else:
                monthly = second / 12 / (1 + step)  # the first row is part of a year: the next one, a step back
        if monthly:
            p["classes"][k]["sip"] = monthly
        if second and third and -0.01 <= step <= 0.5:
            p["classes"][k]["step_up"] = round(step, 4)
    if "equity_mf" in p["classes"] and "debt" in written:  # EPF and the like grow with salary
        p["classes"]["debt"]["step_up"] = p["income"]["growth"]


def _returns(wb, names: dict, p: dict) -> None:
    sheets = {
        "equity_mf": "equity mutual fund growth chart",
        "direct_equity": "direct equity growth chart",
        "crypto": "crypto growth chart",
        "gold": "gold growth chart",
        "intl_equity": "esops-rsu-international",
    }
    for k, sheet in sheets.items():
        if sheet not in names:
            continue
        ws = wb[names[sheet]]
        for row in ws.iter_rows(min_row=1, max_row=4):
            for c in row:
                if isinstance(c.value, float) and 0 < c.value < 0.5:
                    p["classes"][k]["return"] = c.value
                    break
            else:
                continue
            break
    if "debt growth chart" in names:
        ws = wb[names["debt growth chart"]]
        hit = _find(ws, "ror")
        if hit:
            rates = [_num(_cell(ws, hit[0], c)) for c in range(hit[1] + 1, hit[1] + 6)]
            rates = [x for x in rates if 0 < x < 0.5]
            if rates:
                p["classes"]["debt"]["return"] = round(sum(rates) / len(rates), 4)
    if "post retirement cashflows" in names:
        ws = wb[names["post retirement cashflows"]]
        hit = _find(ws, "growth/ inflation") or _find(ws, "growth")
        if hit:
            vals = [_cell(ws, hit[0], c) for c in range(hit[1] + 1, hit[1] + 6)]
            nums = [v for v in vals if isinstance(v, float) and 0 < v < 0.5]
            if len(nums) >= 2:
                p["post"]["return"], p["post"]["inflation"] = nums[0], nums[1]
    if "hlv" in names:
        ws = wb[names["hlv"]]
        hit = _find(ws, "no of years")
        if hit:
            label = str(_cell(ws, hit[0], hit[1]))
            m = re.search(r"(\d{2,3})\s*-\s*age", label, re.I)
            if m:
                p["life_age"] = int(m.group(1))
