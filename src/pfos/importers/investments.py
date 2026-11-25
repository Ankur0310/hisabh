"""Investment report parsers: INDmoney equity orders, INDmoney mutual fund holdings, INDmoney US orders,
CoinDCX instant orders.

V0 tracks invested amount (BR-V1/V4): money put in − money taken out per platform.
- Indian stocks/ETFs, crypto: each buy = money in (investment), each sell = money out (withdrawal).
- Mutual funds: holdings snapshot with invested value per fund (sets the account to that total).
- US stocks: orders are in USD; kept as orders. INR invested comes from your bank payments (M5).
"""

import io
import re
from datetime import datetime
from decimal import Decimal

import pdfplumber

from pfos.domain.money import to_paise
from pfos.importers.base import ParsedRow, ParsedStatement, ParseError, parse_date
from pfos.importers.pdf_text import pdf_lines

ISIN = r"IN[EF][A-Z0-9]{7,9}[0-9A-Z]"  # some reports clip the last character


def _num(d: Decimal) -> str:
    return format(d.normalize(), "f")


def equity_key(day, hhmm: str, isin: str, side: str, qty: Decimal, price: Decimal) -> str:
    """Same order → same key in the PDF and Excel reports (PDF clips order IDs and ISINs)."""
    h, m = hhmm.split(":")[:2]
    return f"EQ|{day.isoformat()}|{int(h):02d}:{int(m):02d}|{isin[:11]}|{side.upper()}|{_num(qty)}|{_num(price)}"


def _number_duplicates(keys):
    seen, out = {}, []
    for k in keys:
        n = seen.get(k, 0)
        seen[k] = n + 1
        out.append(k if n == 0 else f"{k}#{n}")
    return out


def _minor(x) -> int:
    """Decimal string → integer hundredths (paise / cents), rounded half up."""
    return to_paise(str(x))


def _apply_unique_refs(st: ParsedStatement):
    """Give repeated identical orders (same minute, qty, price) distinct keys, in report order."""
    keys = _number_duplicates([o["order_ref"] for o in st.orders])
    for o, r, k in zip(st.orders, st.rows, keys):
        o["order_ref"] = r.reference = k


class IndmoneyEquityParser:
    source, label = "indmoney_equity", "INDmoney equity"

    def can_parse(self, text):
        return "EQUITY TRANSACTIONS REPORT" in text.upper()

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        joined = "\n".join(lines)
        st = ParsedStatement(source=self.source, kind="orders")
        m = re.search(
            r"Equity transactions report for the period:\s*(\d{2}-\d{2}-\d{4})\s*to\s*(\d{2}-\d{2}-\d{4})", joined, re.I
        )
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d-%m-%Y",)), parse_date(m.group(2), ("%d-%m-%Y",))
        section = joined.split("FNO transactions report")[0]
        row = re.compile(
            r"^\s*(\d{1,2}/\d{1,2}/\d{2})\s+(\d{1,2}:\d{2})\s+(.*?)\s*(" + ISIN + r")\s*(BUY|SELL)\s+"
            r"(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(NSE|BSE)\s+(\d+)\s*(\w+)?",
            re.I,
        )
        skipped = 0
        for l in section.split("\n"):
            m = row.match(l)
            if not m:
                if re.match(r"^\s*\d{1,2}/\d{1,2}/\d{2}\s+\d{1,2}:\d{2}", l):
                    skipped += 1
                continue
            status = (m.group(10) or "").upper()
            if status and not status.startswith("EXEC") and not status.endswith("XECUTED"):
                continue
            when = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%m/%d/%y %H:%M")  # US-style dates
            name_sym = " ".join(m.group(3).split())
            isin, side, qty, price = m.group(4), m.group(5).upper(), Decimal(m.group(6)), Decimal(m.group(7))
            value = _minor(qty * price)
            key = equity_key(when.date(), m.group(2), isin, side, qty, price)
            st.orders.append(
                dict(
                    identifier=isin,
                    name=name_sym,
                    side=side.lower(),
                    quantity=str(qty),
                    price=str(price),
                    currency="INR",
                    amount_minor=value,
                    fees_minor=0,
                    order_ref=key,
                    executed_at=when.date().isoformat(),
                    exchange=m.group(8),
                    exchange_order_id=m.group(9),
                )
            )
            st.rows.append(
                ParsedRow(
                    when.date(),
                    value,
                    "in" if side == "BUY" else "out",
                    f"{side} {qty} × {name_sym} @ ₹{price} ({m.group(8)})",
                    reference=key,
                    extra={
                        "txn_type": "investment" if side == "BUY" else "investment_withdrawal",
                        "isin": isin,
                        "exchange_order_id": m.group(9),
                    },
                )
            )
        if skipped:
            st.errors.append(f"{skipped} order line(s) couldn't be read.")
        _apply_unique_refs(st)
        st.rows.sort(key=lambda r: r.date)
        if not st.period_from and st.rows:
            st.period_from, st.period_to = st.rows[0].date, st.rows[-1].date
        st.notes.append("Invested amount = buys − sells at the order price. Brokerage isn't in this report.")
        if st.period_from:
            st.notes.append(
                f"Holdings bought before {st.period_from:%d %b %Y} aren't in this report: add earlier years' "
                "reports, or set the opening invested amount on the account."
            )
        st.validate()
        return st


def parse_equity_table(rows) -> ParsedStatement:
    """INDmoney 'Equity transactions report' exported as Excel/CSV (real dates, full ISINs)."""
    st = ParsedStatement(source="indmoney_equity", kind="orders")
    hi = None
    for i, r in enumerate(rows[:40]):
        low = [str(c).strip().lower() for c in r]
        if "isin" in low and "type" in low and "quantity" in low and "price" in low:
            hi, cols = i, {h: j for j, h in enumerate(low)}
            break
    if hi is None:
        raise ParseError("Couldn't find the header row (Execution Date, Scrip Name, ISIN, Type, Quantity, Price…).")
    for r in rows[:hi]:
        joined = " ".join(str(c) for c in r)
        m = re.search(r"(\d{2}-\d{2}-\d{4})\s*to\s*(\d{2}-\d{2}-\d{4})", joined)
        if m:
            st.period_from, st.period_to = parse_date(m.group(1), ("%d-%m-%Y",)), parse_date(m.group(2), ("%d-%m-%Y",))

    def get(r, k):
        return r[cols[k]] if k in cols and cols[k] < len(r) else ""

    for r in rows[hi + 1 :]:
        side = str(get(r, "type")).strip().upper()
        if side not in ("BUY", "SELL"):
            if any(str(c).strip().lower().startswith(("fno", "commodity")) for c in r):
                break
            continue
        status = str(get(r, "order status")).strip().lower()
        if status and not status.startswith("exec"):
            continue
        try:
            raw_when = str(get(r, "execution date")).strip()
            when = parse_date(raw_when)
            tm = re.search(r"(\d{1,2}):(\d{2})", raw_when)
            hhmm = f"{tm.group(1)}:{tm.group(2)}" if tm else "00:00"
            qty, price = (
                Decimal(str(get(r, "quantity")).replace(",", "")),
                Decimal(str(get(r, "price")).replace(",", "")),
            )
        except Exception:
            st.errors.append(f"Couldn't read an order row: {str(get(r, 'scrip symbol'))}")
            continue
        isin, sym, name = (
            str(get(r, "isin")).strip(),
            str(get(r, "scrip symbol")).strip(),
            str(get(r, "scrip name")).strip(),
        )
        exch_id = str(get(r, "exchange order id")).strip()
        ref = equity_key(when, hhmm, isin, side, qty, price)
        value = _minor(qty * price)
        exch = str(get(r, "exchange")).strip()
        st.orders.append(
            dict(
                identifier=isin,
                name=f"{name} {sym}".strip(),
                side=side.lower(),
                quantity=str(qty),
                price=str(price),
                currency="INR",
                amount_minor=value,
                fees_minor=0,
                order_ref=ref,
                executed_at=when.isoformat(),
                exchange=exch,
                exchange_order_id=exch_id,
            )
        )
        st.rows.append(
            ParsedRow(
                when,
                value,
                "in" if side == "BUY" else "out",
                f"{side} {qty} × {name} {sym} @ ₹{price} ({exch})",
                reference=ref,
                extra={
                    "txn_type": "investment" if side == "BUY" else "investment_withdrawal",
                    "isin": isin,
                    "exchange_order_id": exch_id,
                },
            )
        )
    _apply_unique_refs(st)
    st.rows.sort(key=lambda r: r.date)
    if not st.period_from and st.rows:
        st.period_from, st.period_to = st.rows[0].date, st.rows[-1].date
    st.notes.append("Invested amount = buys − sells at the order price. Brokerage isn't in this report.")
    if st.period_from:
        st.notes.append(
            f"Holdings bought before {st.period_from:%d %b %Y} aren't in this report: add earlier years' "
            "reports, or set the opening invested amount on the account."
        )
    st.validate()
    return st


CAS_ROW = re.compile(
    r"^\s*(?P<folio>[\d/]+?)\s?(?P<isin>INF[0-9A-Z]{9})\s+(?P<name>.*?)\s+(?P<cost>[\d,]+\.\d+)\s+"
    r"(?P<units>[\d,]+\.\d+)\s+(?P<date>\d{2}-[A-Za-z]{3}-\d{4})\s+(?P<nav>[\d,]+\.\d+)\s+"
    r"(?P<mv>[\d,]+\.\d+)\s+(?P<rta>CAMS|KFINTECH)\s*$",
    re.I,
)


def is_cams_summary(text: str) -> bool:
    u = text.upper()
    return "CONSOLIDATED ACCOUNT SUMMARY" in u and ("CAMS" in u or "KFINTECH" in u)


def parse_cams_summary(lines) -> ParsedStatement:
    """D79: CAMS + KFintech 'Consolidated Account Summary' — every mutual fund folio you hold (all platforms),
    with cost value (= invested), units and market value. Read as a holdings snapshot like INDmoney's report."""
    joined = "\n".join(lines)
    st = ParsedStatement(source="indmoney_mf", kind="snapshot")
    m = re.search(r"As on\s+(\d{2}-[A-Za-z]{3}-\d{4})", joined)
    if not m:
        raise ParseError("Couldn't find the 'As on' date in this CAS.")
    as_of = datetime.strptime(m.group(1), "%d-%b-%Y").date()
    st.period_from = st.period_to = as_of
    cur = None
    for l in lines:
        r = CAS_ROW.match(l)
        if r:
            cur = dict(
                identifier=r["isin"],
                name=" ".join(r["name"].split()),
                quantity=r["units"].replace(",", ""),
                invested_paise=to_paise(r["cost"].replace(",", "")),
                current_paise=to_paise(r["mv"].replace(",", "")),
                folio=r["folio"].split("/")[0][-4:] if r["folio"] else "",
            )
            st.holdings.append(cur)
            continue
        if re.match(r"^\s*Total\s+[\d,]+\.\d+", l) or l.strip().startswith(("Page ", "Loads and Fees")):
            cur = None
            continue
        if cur is not None and l.strip() and not re.search(r"\d{2}-[A-Za-z]{3}-\d{4}", l):
            cur["name"] = (cur["name"] + " " + l.strip())[:160]  # scheme names wrap onto the next line
    st.holdings = [h for h in st.holdings if h["invested_paise"] or float(h["quantity"] or 0)]
    if not st.holdings:
        raise ParseError("No fund rows found in this CAS.")
    invested = sum(h["invested_paise"] for h in st.holdings)
    market = sum(h["current_paise"] for h in st.holdings)
    tot = re.search(r"^\s*Total\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)", joined, re.M)
    if tot:
        if to_paise(tot.group(1).replace(",", "")) != invested:
            st.errors.append(
                f"Fund rows add up to ₹{invested / 100:,.2f}; CAS total is ₹{to_paise(tot.group(1).replace(',', '')) / 100:,.2f}."
            )
        if to_paise(tot.group(2).replace(",", "")) != market:
            st.errors.append(
                f"Market values add up to ₹{market / 100:,.2f}; CAS total is ₹{to_paise(tot.group(2).replace(',', '')) / 100:,.2f}."
            )
    st.opening_paise = st.closing_paise = invested
    st.notes.append(
        f"CAMS + KFintech summary: {len(st.holdings)} folio(s) on {as_of:%d %b %Y}; invested ₹{invested / 100:,.2f}, "
        f"market value ₹{market / 100:,.2f} (kept for later; V0 uses invested)."
    )
    st.validate()
    return st


# ---------------------------------------------------------------- D80: detailed CAS (transactions)
_D = r"\d{2}-[A-Za-z]{3}-\d{4}"
_N = r"\(?[\d,]+\.\d+\)?"
CAS_TXN = re.compile(
    rf"^\s*(?P<date>{_D})\s+(?P<desc>.*?)\s+(?P<amt>{_N})\s+(?P<units>{_N})\s+(?P<price>[\d,]+\.\d+)\s+"
    rf"(?P<bal>[\d,]+\.\d+)\s*$"
)
CAS_STAMP = re.compile(rf"^\s*(?P<date>{_D})\s+\*+\s*Stamp Duty\s*\*+\s+(?P<amt>[\d,]+\.\d+)\s*$", re.I)
CAS_CLOSE = re.compile(
    r"Closing Unit Balance:\s*(?P<units>[\d,]+\.\d+).*?Total Cost Value:\s*(?P<cost>[\d,]+\.\d+)"
    r".*?Market Value on\s*\S+:\s*INR\s*(?P<mv>[\d,]+\.\d+)",
    re.I,
)


def is_cams_detailed(text: str) -> bool:
    u = " ".join(text.upper().split())
    return "CONSOLIDATED ACCOUNT STATEMENT" in u and "OPENING UNIT BALANCE" in u


def _dec(x: str) -> Decimal:
    x = x.strip()
    neg = x.startswith("(")
    v = Decimal(x.strip("()").replace(",", ""))
    return -v if neg else v


def _scheme_name(block: list) -> tuple:
    text = " ".join(l.strip() for l in block)
    isin = re.search(r"ISIN:\s*(INF[0-9A-Z]{9})", text)
    text = re.sub(r"Registrar\s*:\s*(CAMS|KFINTECH)?", " ", text, flags=re.I)
    text = re.sub(r"\(Advisor:[^)]*\)", " ", text)
    name = text.split("ISIN:")[0]
    name = re.sub(r"^\s*[A-Z0-9]+-", "", name.strip())  # scheme code, e.g. "B153GZ-"
    name = re.sub(r"\((formerly[^)]*|Non[\s-]*-?\s*Demat|Demat)\)", " ", name, flags=re.I)
    name = re.sub(r"\(Non\s*$", " ", name.strip())
    name = " ".join(name.replace(" -Demat)", " ").split()).strip(" -")
    return (isin.group(1) if isin else ""), name[:160]


def parse_cams_detailed(lines) -> ParsedStatement:
    """D80: CAMS + KFintech detailed 'Consolidated Account Statement' — every purchase, SIP and redemption
    per folio. Read as a statement: money in = purchase + stamp duty (what left your bank); money out = the
    cost of the units redeemed (first in, first out, as the CAS does), so the balance is the invested cost
    and matches the CAS's 'Total Cost Value'. Redemption gains are noted on the row."""
    joined = "\n".join(lines)
    st = ParsedStatement(source="indmoney_mf", kind="statement")
    m = re.search(rf"({_D})\s+To\s+({_D})", joined)
    if not m:
        raise ParseError("Couldn't find the statement period in this CAS.")
    st.period_from = datetime.strptime(m.group(1), "%d-%b-%Y").date()
    st.period_to = datetime.strptime(m.group(2), "%d-%b-%Y").date()
    schemes, cur, folio, block, in_hdr = [], None, "", [], False
    for l in lines:
        t = l.strip()
        fm = re.match(r"^Folio No:\s*(\d+)", t)
        if fm:
            folio, block, in_hdr, cur = fm.group(1), [], True, None
            continue
        if in_hdr:
            om = re.search(r"Opening Unit Balance:\s*([\d,]+\.\d+)", t)
            if om:
                isin, name = _scheme_name(block[1:] if len(block) > 1 else block)  # first line = investor name
                cur = dict(
                    isin=isin,
                    name=name,
                    folio=folio,
                    opening=_dec(om.group(1)),
                    lots=[],
                    units=Decimal(0),
                    rows=[],
                    close=None,
                )
                schemes.append(cur)
                in_hdr = False
            elif t and not t.startswith("Nominee") and t not in ("CAMS", "KFINTECH"):
                block.append(t)
            continue
        if cur is None:
            continue
        cm = CAS_CLOSE.search(t)
        if cm:
            cur["close"] = dict(
                units=_dec(cm["units"]),
                cost=to_paise(cm["cost"].replace(",", "")),
                mv=to_paise(cm["mv"].replace(",", "")),
            )
            cur = None
            continue
        sm = CAS_STAMP.match(l)
        if sm:
            stamp = to_paise(sm["amt"].replace(",", ""))
            if cur["rows"] and cur["rows"][-1].direction == "in":
                cur["rows"][-1].amount_paise += stamp
                cur["lots"][-1][1] += stamp
            else:
                st.warnings.append(
                    f"Stamp duty ₹{stamp / 100:,.2f} on {sm['date']} without a purchase ({cur['name']})."
                )
            continue
        tm = CAS_TXN.match(l)
        if not tm:
            continue
        day = datetime.strptime(tm["date"], "%d-%b-%Y").date()
        amt, units, bal = _dec(tm["amt"]), _dec(tm["units"]), _dec(tm["bal"])
        cur["units"] += units
        if cur["units"] + cur["opening"] != bal:
            st.errors.append(
                f"{cur['name']} (folio …{cur['folio'][-4:]}), {day:%d %b %Y}: units add up to "
                f"{cur['units'] + cur['opening']} but the CAS shows {bal}."
            )
            cur["units"] = bal - cur["opening"]
        desc = " ".join(tm["desc"].split())
        short = cur["name"].split(" - ")[0][:60]
        if units > 0:
            paise = to_paise(str(amt))
            cur["lots"].append([units, paise])
            cur["rows"].append(
                ParsedRow(
                    date=day,
                    amount_paise=paise,
                    direction="in",
                    narration=f"MF buy · {short} · {desc} · folio …{cur['folio'][-4:]}",
                    reference=f"cas|{cur['folio']}|{cur['isin']}|{day}|{units}",
                    extra={"txn_type": "investment", "isin": cur["isin"], "units": str(units)},
                )
            )
        elif units < 0:
            left, cost = -units, 0
            while left > 0 and cur["lots"]:
                lot = cur["lots"][0]
                take = min(left, lot[0])
                part = lot[1] if take == lot[0] else int((Decimal(lot[1]) * take / lot[0]).to_integral_value())
                cost += part
                lot[0] -= take
                lot[1] -= part
                left -= take
                if lot[0] == 0:
                    cur["lots"].pop(0)
            sale = to_paise(str(-amt))
            cur["rows"].append(
                ParsedRow(
                    date=day,
                    amount_paise=cost,
                    direction="out",
                    narration=f"MF sell · {short} · {desc} · folio …{cur['folio'][-4:]}",
                    reference=f"cas|{cur['folio']}|{cur['isin']}|{day}|{units}",
                    extra={
                        "txn_type": "investment_withdrawal",
                        "isin": cur["isin"],
                        "units": str(units),
                        "sale_paise": sale,
                        "gain_paise": sale - cost,
                    },
                )
            )
    if not schemes:
        raise ParseError("No folios found in this CAS.")
    invested = market = 0
    for sc in schemes:
        cl = sc["close"]
        label = f"{sc['name']} (folio …{sc['folio'][-4:]})"
        if sc["opening"]:
            st.errors.append(
                f"{label} already had {sc['opening']} units on {st.period_from:%d %b %Y}; their cost isn't in "
                "this CAS. Download the CAS from an earlier date (or since inception)."
            )
        if cl is None:
            st.errors.append(f"{label}: closing balance line not found.")
            continue
        if sc["units"] + sc["opening"] != cl["units"]:
            st.errors.append(
                f"{label}: units add up to {sc['units'] + sc['opening']}, closing balance is {cl['units']}."
            )
        mine = sum(r.amount_paise if r.direction == "in" else -r.amount_paise for r in sc["rows"])
        diff = cl["cost"] - mine
        sells = [r for r in sc["rows"] if r.direction == "out"]
        if diff and sells and abs(diff) <= 100 * len(sells):  # paise of rounding in the RTA's cost split
            sells[-1].amount_paise -= diff
            sells[-1].extra["gain_paise"] += diff
        elif diff and not sc["opening"]:
            st.errors.append(
                f"{label}: purchases − redemptions = ₹{mine / 100:,.2f}, CAS cost value is ₹{cl['cost'] / 100:,.2f}."
            )
        for r in sells:
            g = r.extra["gain_paise"]
            r.narration += (
                f" · sold for ₹{r.extra['sale_paise'] / 100:,.2f} ({'gain' if g >= 0 else 'loss'} ₹{abs(g) / 100:,.2f})"
            )
        st.rows.extend(sc["rows"])
        invested += cl["cost"]
        market += cl["mv"]
        if cl["units"] > 0:
            st.holdings.append(
                dict(
                    identifier=sc["isin"],
                    name=sc["name"],
                    quantity=str(cl["units"]),
                    invested_paise=cl["cost"],
                    current_paise=cl["mv"],
                    folio=sc["folio"][-4:],
                )
            )
    st.rows.sort(key=lambda r: r.date)
    tot = re.search(r"^\s*Total\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)", joined, re.M)
    if tot:
        if to_paise(tot.group(1).replace(",", "")) != invested:
            st.errors.append(f"Folios add up to ₹{invested / 100:,.2f} cost; CAS portfolio total is ₹{tot.group(1)}.")
        if to_paise(tot.group(2).replace(",", "")) != market:
            st.errors.append(
                f"Folios add up to ₹{market / 100:,.2f} market value; CAS portfolio total is ₹{tot.group(2)}."
            )
    st.opening_paise, st.closing_paise = 0, invested
    gains = sum(r.extra["gain_paise"] for r in st.rows if r.direction == "out")
    st.notes.append(
        f"CAMS + KFintech detailed CAS {st.period_from:%d %b %Y} – {st.period_to:%d %b %Y}: "
        f"{len(schemes)} folio(s), {sum(r.direction == 'in' for r in st.rows)} purchases, "
        f"{sum(r.direction == 'out' for r in st.rows)} redemptions; invested now ₹{invested / 100:,.2f}, "
        f"market value ₹{market / 100:,.2f}; booked gain on redemptions ₹{gains / 100:,.2f}."
    )
    st.validate()
    return st


class IndmoneyMfParser:
    source, label = "indmoney_mf", "Mutual funds (INDmoney report or CAMS/KFintech CAS)"

    def can_parse(self, text):
        u = text.upper()
        return (
            ("HOLDINGS REPORT AS ON" in u and "INVESTED VALUE" in u) or is_cams_summary(text) or is_cams_detailed(text)
        )

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        joined = "\n".join(lines)
        if is_cams_detailed(joined):
            return parse_cams_detailed(lines)
        if is_cams_summary(joined):
            return parse_cams_summary(lines)
        st = ParsedStatement(source=self.source, kind="snapshot")
        m = re.search(r"Holdings report as on\s*(\d{2}-\d{2}-\d{4})", joined, re.I)
        if not m:
            raise ParseError("Couldn't find the 'as on' date in this mutual fund holdings report.")
        as_of = parse_date(m.group(1), ("%d-%m-%Y",))
        st.period_from = st.period_to = as_of
        tot = re.search(r"Total Invested value\s+([\d,]+\.\d{1,2})", joined, re.I)
        cur = re.search(r"Total Current value\s+([\d,]+\.\d{1,2})", joined, re.I)
        row = re.compile(
            r"^\s*(.*?)\s*(" + ISIN + r")\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{1,2})\s+([\d,]+\.\d{1,2})\s*(\S*)\s*$"
        )
        for l in lines:
            m = row.match(l)
            if not m:
                continue
            st.holdings.append(
                dict(
                    identifier=m.group(2),
                    name=" ".join(m.group(1).split()),
                    quantity=m.group(3),
                    invested_paise=to_paise(m.group(4)),
                    current_paise=to_paise(m.group(5)),
                    folio=m.group(6)[-4:] if m.group(6) else "",
                )
            )
        invested = sum(h["invested_paise"] for h in st.holdings)
        st.opening_paise = st.closing_paise = invested
        if tot and to_paise(tot.group(1)) != invested:
            st.errors.append(
                f"Fund rows add up to ₹{invested / 100:,.2f}; report total is ₹{to_paise(tot.group(1)) / 100:,.2f}."
            )
        if cur:
            st.notes.append(
                f"Current value ₹{to_paise(cur.group(1)) / 100:,.2f} is kept for later; V0 uses invested value."
            )
        st.notes.append(f"{len(st.holdings)} fund holding(s) on {as_of:%d %b %Y}; invested ₹{invested / 100:,.2f}.")
        st.validate()
        return st


class IndmoneyUsParser:
    source, label = "indmoney_us", "INDmoney US stocks"

    def can_parse(self, text):
        return "INDMONEY GLOBAL" in text.upper()

    def parse(self, data: bytes) -> ParsedStatement:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        st = ParsedStatement(source=self.source, kind="orders")
        row = re.compile(
            r"^\s*(\d{4}-\d{2}-(?:\d{2})?)\s+(\S+)\s+(Buy|Sell)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+"
            r"(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\w+)",
            re.I | re.M,
        )
        buys = sells = comm = Decimal(0)
        months = []
        for m in row.finditer(text):
            d = m.group(1)
            month_only = d.endswith("-")
            day = d + "01" if month_only else d
            side = m.group(3).lower()
            amount, fee = Decimal(m.group(6)), Decimal(m.group(7))
            buys += amount if side == "buy" else 0
            sells += amount if side == "sell" else 0
            comm += fee
            months.append(day[:7])
            st.orders.append(
                dict(
                    identifier=m.group(2),
                    name=m.group(2),
                    side=side,
                    quantity=m.group(4),
                    price=m.group(5),
                    currency="USD",
                    amount_minor=_minor(amount),
                    fees_minor=_minor(fee),
                    order_ref=f"US-{day}-{m.group(2)}-{side}-{m.group(4)}",
                    executed_at=day,
                    date_is_month_only=month_only,
                    status=m.group(8),
                )
            )

        def total(label):
            mm = re.search(label + r"\w*\s+(\d+(?:\.\d+)?)", text)
            return Decimal(mm.group(1)) if mm else None

        for label, got in (("Total Buy", buys), ("Total Sel", sells), ("Total Com", comm)):
            want = total(label)
            if want is not None and abs(want - got) > Decimal("0.05"):
                st.errors.append(f"{label}: orders add up to ${got}, report says ${want}.")
        if st.orders:
            st.period_from = parse_date(min(o["executed_at"] for o in st.orders), ("%Y-%m-%d",))
            st.period_to = parse_date(max(o["executed_at"] for o in st.orders), ("%Y-%m-%d",))
        if any(o.get("date_is_month_only") for o in st.orders):
            st.notes.append("This PDF cuts off the trade day; orders are dated the 1st of their month.")
        st.notes.append(
            f"{len(st.orders)} US order(s): bought ${buys:.2f}, sold ${sells:.2f}, commission ${comm:.2f}. "
            "Kept in USD; the rupees invested come from your bank payments to INDmoney (linked in M5)."
        )
        st.validate()
        return st


class CoinDcxParser:
    source, label = "coindcx", "CoinDCX"

    def can_parse(self, text):
        u = text.upper()
        return "INSTANT ORDERS" in u or "COINDCX" in u.replace(" ", "")

    def parse(self, data: bytes) -> ParsedStatement:
        lines = pdf_lines(data)
        st = ParsedStatement(source=self.source, kind="orders")
        row = re.compile(
            r"^\s*([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\s+([A-Z0-9]+)\s+"
            r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+(Buy|Sell)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+"
            r"(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)(?:\s+(\d+(?:\.\d+)?))?",
            re.I,
        )
        for l in lines:
            m = row.match(l)
            if not m:
                continue
            tid, coin, when, side = m.group(1), m.group(2), m.group(3), m.group(4).lower()
            price, qty, gross, fees, n9 = (Decimal(m.group(i)) for i in range(5, 10))
            n10 = Decimal(m.group(10)) if m.group(10) else None
            # columns: price, qty, gross, fees, [tds], net  (TDS column can be empty on buys)
            net, tds = (n10, n9) if n10 is not None else (n9, Decimal(0))
            expected = gross + fees if side == "buy" else gross - fees
            if n10 is not None and abs(n9 - expected) <= Decimal("0.05") and abs(n10 - expected) > Decimal("0.05"):
                net, tds = n9, n10  # D65: newer reports print Net before TDS
            if (
                n10 is None
                and gross > 0
                and abs(n9 - gross / 100) <= Decimal("0.02")
                and abs(expected - n9) > Decimal("0.05")
            ):
                # D65: the 9th number is the 1% TDS, the net column is missing on this line (crypto-to-crypto trade)
                tds, net = n9, expected  # as on other rows, Net = Gross ± Fees (TDS shown separately)
                st.warnings.append(
                    f"Order {tid[:8]}: Net column empty in the report; used gross ± fees "
                    f"(₹{net:.2f}); TDS ₹{tds:.2f} noted."
                )
            if abs(expected - net) > Decimal("0.05"):
                st.errors.append(f"Order {tid[:8]}: gross ± fees ({expected}) doesn't equal net ({net}).")
            d = datetime.strptime(when, "%Y-%m-%d %H:%M:%S").date()
            st.orders.append(
                dict(
                    identifier=coin,
                    name=coin,
                    side=side,
                    quantity=str(qty),
                    price=str(price),
                    currency="INR",
                    amount_minor=_minor(net),
                    fees_minor=_minor(fees),
                    order_ref=tid,
                    executed_at=d.isoformat(),
                )
            )
            st.rows.append(
                ParsedRow(
                    d,
                    _minor(net),
                    "in" if side == "buy" else "out",
                    f"{side.upper()} {qty} {coin} @ ₹{price} (fees ₹{fees})",
                    reference=tid,
                    extra={"txn_type": "investment" if side == "buy" else "investment_withdrawal"},
                )
            )
        st.rows.sort(key=lambda r: r.date)
        mm = re.search(r"(\d{1,2}-[A-Za-z]{3}-\d{4})\s*to\s*(\d{1,2}-[A-Za-z]{3}-\d{4})", "\n".join(lines))
        if mm:
            st.period_from, st.period_to = (
                parse_date(mm.group(1), ("%d-%b-%Y",)),
                parse_date(mm.group(2), ("%d-%b-%Y",)),
            )
        elif st.rows:
            st.period_from, st.period_to = st.rows[0].date, st.rows[-1].date
        st.notes.append("Invested amount = net paid on buys (incl. fees) − net received on sells.")
        st.validate()
        return st


INVESTMENT_PARSERS = [IndmoneyEquityParser(), IndmoneyMfParser(), IndmoneyUsParser(), CoinDcxParser()]
