"""M3: cards and investments through the import pipeline (initial + monthly)."""

import json
from datetime import date

import pytest
from sqlalchemy import select
from tests.pdfgen import text_pdf
from tests.test_m3_parsers import COINDCX, EQUITY, MF, SBI_CARD, US, ZET

from pfos.db.models import Account, Holding, ImportBatch, InvestmentOrder, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc
from webcheck import said


@pytest.fixture
def setup(logged_in):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
    return logged_in, ids


def run(c, mode, items, force=False):
    with session_scope() as s:
        bid = svc.open_batch(s, mode).id
    for acct_id, name, data in items:
        c.post(f"/import/batch/{bid}/upload/{acct_id}", files=[("files", (name, data, "application/pdf"))])
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        summary = json.loads(s.get(ImportBatch, bid).summary_json)
    r = c.post(f"/import/batch/{bid}/commit", data={"force": "1"} if force else {})
    assert "Imported" in said(r), said(r)
    return bid, summary


def test_card_initial_import_t0_and_types(setup):
    c, ids = setup
    zet = ids["SBM ZET card"]
    _, sm = run(c, "initial", [(zet, "zet.pdf", text_pdf(ZET))])
    assert sm["accounts"][str(zet)]["t0_opening"] == 1000_00
    with session_scope() as s:
        a = s.get(Account, zet)
        assert a.opening_balance_paise == 1000_00  # outstanding at t0
        assert acct_svc.balances(s)[zet] == 1405_35  # = total amount due
        txns = {t.raw_narration[:20]: t for t in s.scalars(select(Transaction).where(Transaction.account_id == zet))}
        assert txns["Bill Payment/Bill Du"].txn_type == "transfer"
        assert txns["INTEREST/FINANCE CHA"].txn_type == "fee"
        assert txns["SURCHARGE_FEE/UPI/DR"].category.name == "Surcharges"
        assert txns["UPI/DR/600000000001/"].category.name == "Groceries & Quick Commerce"
        # FD behind the card is untouched
        assert acct_svc.balances(s)[ids["SBM ZET FD"]] == 0


def test_sbi_card_emi_and_credit_balance(setup):
    c, ids = setup
    card = ids["SBI Flipkart card"]
    run(c, "initial", [(card, "sbi.pdf", text_pdf(SBI_CARD))])
    with session_scope() as s:
        assert acct_svc.balances(s)[card] == -117_00  # card in credit
        emi = list(s.scalars(select(Transaction).where(Transaction.is_emi_conversion.is_(True))))
        assert len(emi) == 2 and all(t.txn_type == "expense" for t in emi)
        r = calc.income_and_expenses(list(s.scalars(select(Transaction))), date(2026, 10, 1), date(2026, 10, 31))
        assert r["expenses"] == 16419_00 + 2704_00  # EMI purchases counted once
        assert r["income"] == 55_25  # cashback


def test_investments_initial_and_net_worth(setup):
    c, ids = setup
    eq, mf, us, cx = (
        ids[n] for n in ("INDmoney Indian stocks", "INDmoney Mutual funds", "INDmoney US stocks", "CoinDCX")
    )
    run(
        c,
        "initial",
        [
            (eq, "eq.pdf", text_pdf(EQUITY)),
            (mf, "mf.pdf", text_pdf(MF)),
            (us, "us.pdf", text_pdf(US)),
            (cx, "cx.pdf", text_pdf(COINDCX)),
        ],
    )
    with session_scope() as s:
        b = acct_svc.balances(s)
        from pfos.services.investments import summary, usd_rate

        inv = {i["account"].id: i for i in summary(s, b)}
        assert b[eq] == inv[eq]["cost_held"]  # D68: cost of shares still held
        assert b[mf] == 25998_70 and s.get(Account, mf).opening_date == date(2026, 11, 22)
        assert b[us] == round(inv[us]["cost_held"] * usd_rate())  # D68: USD cost × ₹/$
        assert b[cx] == inv[cx]["cost_held"]  # D68: cost of coins still held
        assert len(list(s.scalars(select(Holding).where(Holding.account_id == mf)))) == 3
        orders = list(s.scalars(select(InvestmentOrder)))
        assert sum(o.currency == "USD" for o in orders) == 3 and len(orders) == 3 + 3 + 3
        txns = list(s.scalars(select(Transaction)))
        r = calc.income_and_expenses(txns, date(2026, 1, 1), date(2026, 12, 31))
        booked = [t for t in txns if t.tag_source == "booked_gain"]  # D68: only booked profit/loss counts
        assert r["income"] == sum(t.amount_paise for t in booked if t.direction == "in")
        assert r["expenses"] == sum(t.amount_paise for t in booked if t.direction == "out")
        nw = calc.net_worth(acct_svc.list_accounts(s), txns)
        assert nw.value == b[eq] + b[mf] + b[cx] + b[us]


def test_monthly_snapshot_adds_difference_and_orders_dedupe(setup):
    c, ids = setup
    mf, cx = ids["INDmoney Mutual funds"], ids["CoinDCX"]
    run(c, "initial", [(mf, "mf.pdf", text_pdf(MF)), (cx, "cx.pdf", text_pdf(COINDCX))])
    newer = [
        [l.replace("22-11-2026", "22-12-2026").replace("25998.70", "35998.70") for l in MF[0]]
        + ["Quant Small Cap Fund INF966L01689 110.306 10000.00 10100.00 999"]
    ]
    more_cx = [
        COINDCX[0]
        + [
            "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee ETH 2026-12-01 10:00:00 Buy 200000 0.003 621.3125 3.66574375 624.9782438"
        ]
    ]
    _, sm = run(c, "monthly", [(mf, "mf_dec.pdf", text_pdf(newer)), (cx, "cx2.pdf", text_pdf(more_cx))])
    assert sm["accounts"][str(mf)]["snapshot_change"] == 10000_00
    assert sm["accounts"][str(cx)]["new"] == 1 and sm["accounts"][str(cx)]["duplicates"] == 3
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[mf] == 35998_70
        assert len(list(s.scalars(select(Holding).where(Holding.account_id == mf)))) == 4
        assert len(list(s.scalars(select(InvestmentOrder).where(InvestmentOrder.account_id == cx)))) == 4


def test_undo_removes_orders_and_holdings(setup):
    c, ids = setup
    mf, cx = ids["INDmoney Mutual funds"], ids["CoinDCX"]
    bid, _ = run(c, "initial", [(mf, "mf.pdf", text_pdf(MF)), (cx, "cx.pdf", text_pdf(COINDCX))])
    c.post(f"/import/batch/{bid}/undo")
    with session_scope() as s:
        assert s.scalar(select(Holding)) is None and s.scalar(select(InvestmentOrder)) is None
        assert s.scalar(select(Transaction)) is None
        assert s.get(Account, mf).opening_balance_paise == 0


def test_wrong_file_under_wrong_account_is_moved(setup):
    c, ids = setup
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    c.post(
        f"/import/batch/{bid}/upload/{ids['SBM ZET card']}",
        files=[("files", ("mf.pdf", text_pdf(MF), "application/pdf"))],
    )
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        f = s.get(ImportBatch, bid).files[0]
        assert f.account_id == ids["INDmoney Mutual funds"] and f.status == "parsed"  # moved to the right account


def test_file_detail_pages(setup):
    c, ids = setup
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    for name, acct, data in [
        ("mf.pdf", "INDmoney Mutual funds", MF),
        ("us.pdf", "INDmoney US stocks", US),
        ("zet.pdf", "SBM ZET card", ZET),
    ]:
        c.post(f"/import/batch/{bid}/upload/{ids[acct]}", files=[("files", (name, text_pdf(data), "application/pdf"))])
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        assert [(f.original_name, f.status) for f in s.get(ImportBatch, bid).files] == [
            ("mf.pdf", "parsed"),
            ("us.pdf", "parsed"),
            ("zet.pdf", "parsed"),
        ]
    files = [f for b in c.get("/api/v1/imports/initial").json()["buckets"] for a in b["accounts"] for f in a["files"]]
    assert sorted(f["name"] for f in files) == ["mf.pdf", "us.pdf", "zet.pdf"]


def test_kept_files_from_before_m3_can_be_read_without_touching_banks(setup, monkeypatch):
    """Files stored as 'unsupported' in an earlier, committed import get read later; bank data stays."""
    c, ids = setup
    from tests.test_m2_import import SEP, csv_statement

    from pfos.importers import registry

    sbi, mf = ids["SBI savings"], ids["INDmoney Mutual funds"]
    real = registry.is_supported
    monkeypatch.setattr(registry, "is_supported", lambda src: src != "indmoney_mf" and real(src))  # pre-M3 world
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    c.post(f"/import/batch/{bid}/upload/{sbi}", files=[("files", ("sep.csv", csv_statement(SEP, 50000.0), "text/csv"))])
    c.post(f"/import/batch/{bid}/upload/{mf}", files=[("files", ("mf.pdf", text_pdf(MF), "application/pdf"))])
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    with session_scope() as s:
        sbi_before = acct_svc.balances(s)[sbi]
        assert acct_svc.balances(s)[mf] == 0
    monkeypatch.setattr(registry, "is_supported", real)  # M3 arrives
    assert [k["name"] for k in c.get("/api/v1/imports").json()["kept"]] == ["mf.pdf"]
    r = c.post("/import/kept")
    assert "Moved 1 kept file" in said(r)
    with session_scope() as s:
        nb = svc.open_batch(s, "initial").id
    c.post(f"/import/batch/{nb}/process")
    assert "Imported" in said(c.post(f"/import/batch/{nb}/commit"))
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[mf] == 25998_70 and b[sbi] == sbi_before
    assert "can be read now" not in c.get("/import").text


def test_kept_or_failed_file_can_be_added_again(setup):
    c, ids = setup
    data = text_pdf(MF)
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    c.post(f"/import/batch/{bid}/upload/{ids['SBM ZET card']}", files=[("files", ("mf.pdf", data, "application/pdf"))])
    c.post(f"/import/batch/{bid}/process")  # fails: wrong account
    r = c.post(
        f"/import/batch/{bid}/upload/{ids['SBM ZET card']}", files=[("files", ("mf.pdf", data, "application/pdf"))]
    )
    assert "already added" not in r.text


def _equity_xlsx():
    import io as _io
    from datetime import datetime as _dt

    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Equity transactions report"
    ws.append(["Equity transactions report for the period: 01-04-2026 to 31-03-2027"])
    ws.append([])
    ws.append(["Name", "Test User"])
    ws.append([])
    ws.append(
        [
            "Execution Date",
            "Scrip Name",
            "Scrip Symbol",
            "ISIN",
            "Type",
            "Quantity",
            "Price",
            "Exchange",
            "Exchange Order Id",
            "Order Status",
        ]
    )
    ws.append(
        [
            _dt(2026, 8, 11, 14, 55),
            "Nuvama Wealth",
            "NUVAMA",
            "INE531F01023",
            "BUY",
            1,
            1873,
            "NSE",
            "1100000000000001",
            "Executed",
        ]
    )
    ws.append(
        [
            _dt(2026, 5, 11, 9, 29),
            "ICICI Gold ETF",
            "GOLDIETF",
            "INF109KC1NT1",
            "BUY",
            52,
            123.37,
            "NSE",
            "1100000000000002",
            "Executed",
        ]
    )
    ws.append(
        [
            _dt(2026, 9, 9, 12, 46),
            "Billionbrains",
            "GROWW",
            "INE0HOQ01053",
            "SELL",
            24,
            194.8,
            "NSE",
            "1100000000000003",
            "Executed",
        ]
    )
    ws.append(
        [
            _dt(2026, 9, 9, 12, 47),
            "Cancelled one",
            "XYZ",
            "INE000000001",
            "BUY",
            5,
            10,
            "NSE",
            "1100000000000004",
            "Cancelled",
        ]
    )
    ws2 = wb.create_sheet("FNO transactions report")
    ws2.append(["No transactions done in the time period"])
    b = _io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_indmoney_equity_excel_report(setup):
    c, ids = setup
    eq = ids["INDmoney Indian stocks"]
    _, sm = run(c, "initial", [(eq, "equity.xlsx", _equity_xlsx())])
    assert sm["accounts"][str(eq)]["new"] == 3  # cancelled order skipped
    with session_scope() as s:
        from pfos.services.investments import summary

        bal = acct_svc.balances(s)
        assert bal[eq] == [i for i in summary(s, bal) if i["account"].id == eq][0]["cost_held"]
        t = s.scalar(select(Transaction).where(Transaction.raw_narration.contains("NUVAMA")))
        assert t.date == date(2026, 8, 11)  # real date from Excel, not US-style text


def test_demat_holdings_statement_is_explained(setup):
    c, ids = setup
    dp = [
        [
            "INDSTOCKS PRIVATE LIMITED",
            "CDSL HOLDING STATEMENT AS ON 01/11/2026",
            "BO ID 1208000000000000",
            "Sr. ISIN Code Company Name Free Bal Tot Qty Rate Value",
            "1 INE002A01018 RELIANCE 10.000 10.000 1300.00 13000.00",
            "DP Statement Page 1 of 1",
        ]
    ]
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    c.post(
        f"/import/batch/{bid}/upload/{ids['INDmoney Indian stocks']}",
        files=[("files", ("hold.pdf", text_pdf(dp), "application/pdf"))],
    )
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        f = s.get(ImportBatch, bid).files[0]
        assert f.status == "failed" and "demat holdings statement" in f.error
        assert not json.loads(s.get(ImportBatch, bid).summary_json)["ready"]  # a failed file blocks import


def test_pdf_under_wrong_account_is_moved(setup):
    c, ids = setup
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    r = c.post(
        f"/import/batch/{bid}/upload/{ids['Cash']}", files=[("files", ("cx.pdf", text_pdf(COINDCX), "application/pdf"))]
    )
    assert r.status_code == 200
    files = [f for b in c.get("/api/v1/imports/initial").json()["buckets"] for a in b["accounts"] for f in a["files"]]
    assert "moved from Cash to CoinDCX" in files[0]["error"]
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        f = s.get(ImportBatch, bid).files[0]
        assert f.account_id == ids["CoinDCX"] and f.status == "parsed"


def test_equity_pdf_and_excel_give_the_same_orders():
    """PDF clips order IDs/ISINs; both formats must produce identical keys so they never double count."""
    from pfos.importers.investments import IndmoneyEquityParser, parse_equity_table
    from pfos.importers.tabular import read_rows

    pdf_lines = [
        [
            "Equity transactions report for the period: 01-04-2026 to 31-03-2027",
            "Execution Date Scrip Name Scrip Symbol ISIN Type Quantity Price Exchange Exchange Order Status",
            " 8/11/26 14:55 Nuvama Wealth NUVAMA INE531F01023 BUY 1 1873 NSE 110000000000 Executed",
            " 5/11/26 9:29 ICICI Gold ETF GOLDIETF INF109KC1NT BUY 52 123.37 NSE 110000000000 Executed",
            " 9/9/26 12:46 Billionbrains GROWW INE0HOQ0105 SELL 24 194.8 NSE 110000000000 Executed",
            "FNO transactions report for the period: 01-04-2026 to 31-03-2027",
        ]
    ]
    a = IndmoneyEquityParser().parse(text_pdf(pdf_lines))
    b = parse_equity_table(read_rows("xlsx", _equity_xlsx()))
    assert sorted(o["order_ref"] for o in a.orders) == sorted(o["order_ref"] for o in b.orders)
    assert len({o["order_ref"] for o in a.orders}) == 3  # clipped identical IDs don't collapse orders
