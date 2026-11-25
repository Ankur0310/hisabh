"""M3: card and investment parsers on synthetic PDFs that follow the real layouts (no real data)."""

from datetime import date

from tests.pdfgen import text_pdf

from pfos.importers.cards import SbiCardParser, SbmZetParser
from pfos.importers.investments import CoinDcxParser, IndmoneyEquityParser, IndmoneyMfParser, IndmoneyUsParser
from pfos.tagging.builtin_rules import classify

ZET = [
    [
        "SBM ZET Credit Card Statement",
        "Statement Date : 10-11-2026          Statement Duration : 10-10-2026 to 09-11-2026",
        "Payment Due Date      Total Amount Due     Minimum Amount Due",
        "25-11-2026            1405.35              100.00",
        "Opening Balance  Purchase/Debits  Finance Charges  Payment/Credit  Total Amount Due",
        "1000.00          1405.350000001   0                1000            1405.35",
        "                         Transactions",
        "Date        Transaction Description/Narration                Purchase/Debit  Payment/Credit",
        "09-10-2026  UPI/DR/600000000001/ZEPTO/YESB/zeptoonline/UPI   225.95          -",
        "12-10-2026  UPI/DR/600000000002/SWIGGY/ICIC/upiswiggy/UPI    237             -",
        "18-10-2026  SURCHARGE_FEE/UPI/DR/600000000003/PETROL/YESB/q1/UPI  1.18     -",
        "22-10-2026  Bill Payment/Bill Due                            -               1000",
        "23-10-2026  UPI/DR/600000000004/RAMU/YESB/q245/UPI           532.93          -",
        "10-11-2026  INTEREST/FINANCE CHARGES                         346.01          -",
        "10-11-2026  FINANCE CHARGES GST                              62.28           -",
        "This is a system generated statement",
    ]
]

SBI_CARD = [
    [
        "GSTIN of SBI Card : 06AAAAA0000A1Z0",
        "Credit Limit ( ` )   Cash Limit ( ` )    Statement Date",
        "1,00,000.00          5,000.00           10 Nov 2026",
        "Previous Balance   Payments, Reversals   Purchases & Other   Fee, Taxes &   Total Outstanding",
        "( ` )              & other Credits ( ` ) Debits ( ` )        Interest ( ` ) ( ` )",
        "2,821.00           22,061.00             19,123.00           0.00           117.00 CR",
        "Date        Transaction Details                          Amount ( ` )",
        "            for Statement Period: 11 Oct 26 to 10 Nov 26",
        "10 Oct 26   CARD CASHBACK CREDIT                          55.25 C",
        "18 Oct 26   PAYMENT RECEIVED 000000000EKT5VX91ZUQMC4      19,184.75 C",
        "22 Oct 26   PAYMENT RECEIVED 000000000EKT5FED208ESQN      2,821.00 C",
        "            TRANSACTIONS FOR TEST USER",
        "09 Oct 26   MYNTRA DESIGNS PRIVATE Bangalore IN (Pay in EMIs)   16,419.00 D",
        "18 Oct 26   AMAZONIN GURGAON IN (Pay in EMIs)             2,704.00 D",
    ]
]

EQUITY = [
    [
        "Equity transactions report for the period: 01-04-2026 to 31-03-2027",
        "Execution Date Scrip Name Scrip Symbol ISIN Type Quantity Price Exchange Exchange Order Status",
        " 11/8/26 14:55 Nuvama Wealth NUVAMA INE531F01023 BUY 1 1873 NSE 1100000000000001 Executed",
        " 11/5/26 9:29 ICICI Prudentia GOLDIETF INF109KC1NT BUY 52 123.37 NSE 1100000000000002 Executed",
        " 9/9/26 12:46 Billionbrains GROWW INE0HOQ0105 SELL 24 194.8 NSE 1100000000000003 Executed",
        "FNO transactions report for the period: 01-04-2026 to 31-03-2027",
        "No transactions done in the time period",
    ]
]

MF = [
    [
        "Holdings report as on 22-11-2026",
        "Summary",
        "Total Invested value    25998.70",
        "Total Current value     27000.00",
        "Fund Name               ISIN          Total Units Invested Value Current Value Folio Number",
        "Navi Nifty 50 Index Fund INF959L01FP2 475.067 7999.60 8105.07 1234567890",
        "ICICI Prudential Banking INF109K013J1 57.454 8999.55 9246.65 43146094",
        "Parag Parikh Flexi Cap  INF879O01027 69.527 8999.55 9648.28 18706666",
    ]
]

US = [
    [
        "Total Trades 3",
        "Total Buy 352.93",
        "Total Sell 97.66",
        "Total Commission 1.38",
        "Trade Date Ticker Side Quantity ($) Price ($) Amount ($) Comm Status Broker",
        "2026-11- NVDA Buy 0.600621 161 96.7 0.3 FILLED INDMONEY GLOBAL",
        "2026-11- META Sell 0.155982 626.116 97.66 0.31 FILLED INDMONEY GLOBAL",
        "2026-11- NVDA Buy 1.600757 160.068 256.23 0.77 FILLED INDMONEY GLOBAL",
    ]
]

COINDCX = [
    [
        "Coin DCX                        REPORTS",
        "NAME                Instant Orders",
        "DURATION",
        "1-Apr-2026 to 31-Dec-2026",
        "Transaction ID  Crypto  Transaction time  Side  Avg Price  Quantity  Gross  Fees  TDS  Net",
        "cdfd9713-5d82-48fe-a4d6-ce50573ac931 BTC 2026-11-16 11:05:22 Buy 6815286.5 0.0000911 621.3125 3.66574375 624.9782438",
        "fe7265dd-d586-4e97-9f55-b4a57d5f99d6 ETH 2026-11-16 07:26:27 Buy 189661.9 0.003275895159 621.3125 3.66574375 624.9782438",
        "0662de0f-e011-4d0d-a483-76a6dcb00925 BTC 2026-11-20 20:11:00 Sell 7852142 0.0001273537845 1000 5.9 10 994.1",
    ]
]


def test_zet_card_balances_and_rows():
    st = SbmZetParser().parse(text_pdf(ZET))
    assert st.ok, st.errors
    assert st.liability and st.opening_paise == 1000_00 and st.closing_paise == 1405_35
    assert len(st.rows) == 7 and sum(r.direction == "in" for r in st.rows) == 1
    assert st.period_from == date(2026, 10, 9)  # rows can start before the stated duration


def test_zet_card_detects_mismatch():
    bad = [[l.replace("532.93", "530.93") for l in ZET[0]]]
    assert not SbmZetParser().parse(text_pdf(bad)).ok


def test_sbi_card_credit_balance_and_emi_flag():
    st = SbiCardParser().parse(text_pdf(SBI_CARD))
    assert st.ok, st.errors
    assert st.closing_paise == -117_00  # overpaid card: credit balance
    emi = [r for r in st.rows if r.extra.get("emi_conversion")]
    assert len(emi) == 2 and all(r.direction == "out" for r in emi)


def test_card_rules():
    k = "credit_card"
    assert classify("Bill Payment/Bill Due", "in", 1, (), k).txn_type == "transfer"
    assert classify("PAYMENT RECEIVED 0000EKT5", "in", 1, (), k).txn_type == "transfer"
    assert classify("CARD CASHBACK CREDIT", "in", 1, (), k).category == "Cashback & Rewards"
    assert classify("INTEREST/FINANCE CHARGES", "out", 1, (), k).txn_type == "fee"
    assert classify("SURCHARGE_FEE/UPI/DR/1/X/Y/z/UPI", "out", 1, (), k).category == "Surcharges"
    assert classify("EMI 2/6 MYNTRA", "out", 1, (), k).txn_type == "emi_adjustment"
    assert classify("MYNTRA DESIGNS IN (Pay in EMIs)", "out", 1, (), k).txn_type == "expense"
    # bank side: 'Bill Payment' alone must not become a card transfer
    assert classify("BILL PAYMENT ELECTRICITY", "in", 1, (), "bank").txn_type == "unclassified"


def test_indmoney_equity_us_dates_clipped_isin_and_sell():
    st = IndmoneyEquityParser().parse(text_pdf(EQUITY))
    assert st.ok and len(st.orders) == 3
    buy = next(r for r in st.rows if "NUVAMA" in r.narration)
    assert buy.date == date(2026, 11, 8) and buy.amount_paise == 1873_00 and buy.direction == "in"
    gold = next(r for r in st.rows if "GOLDIETF" in r.narration)
    assert gold.amount_paise == 6415_24  # 52 × 123.37 (clipped ISIN still read)
    sell = next(r for r in st.rows if "GROWW" in r.narration)
    assert sell.direction == "out" and sell.extra["txn_type"] == "investment_withdrawal"


def test_mf_snapshot_totals():
    st = IndmoneyMfParser().parse(text_pdf(MF))
    assert st.ok and st.kind == "snapshot" and len(st.holdings) == 3
    assert st.opening_paise == st.closing_paise == 25998_70 and st.period_to == date(2026, 11, 22)
    bad = [[l.replace("25998.70", "25000.00") for l in MF[0]]]
    assert not IndmoneyMfParser().parse(text_pdf(bad)).ok


def test_us_orders_totals_and_month_only_dates():
    st = IndmoneyUsParser().parse(text_pdf(US))
    assert st.ok, st.errors
    assert len(st.orders) == 3 and not st.rows and st.orders[0]["currency"] == "USD"
    assert st.orders[0]["executed_at"] == "2026-11-01" and st.orders[0]["date_is_month_only"]


def test_coindcx_buy_sell_with_tds():
    st = CoinDcxParser().parse(text_pdf(COINDCX))
    assert st.ok, st.errors
    assert len(st.rows) == 3
    buy = st.rows[0]
    assert buy.amount_paise == 624_98 and buy.direction == "in"
    sell = next(r for r in st.rows if r.direction == "out")
    assert sell.amount_paise == 994_10  # net after fees and TDS column
    assert st.period_to == date(2026, 12, 31)


def test_coindcx_row_without_net_uses_gross_plus_fees():
    rows = COINDCX[0][:5] + [
        "8bbeced0-1111-4222-8333-944455556666 USDT 2026-02-10 10:00:00 Buy 89.5 1.15 103.72 0.6117891 1.043317891",
    ]
    st = CoinDcxParser().parse(text_pdf([rows]))
    assert st.ok, st.errors
    assert st.rows[0].amount_paise == 104_33 and any("Net column empty" in w for w in st.warnings)


def test_coindcx_net_before_tds_column_order():
    rows = COINDCX[0][:5] + [
        "8bbeced0-c303-44fd-a946-90f14a3151d3 BTC 2025-09-13 18:00:43 Sell 10340000 0.00001015 104.951 0.6192109 104.3317891 1.043317891",
    ]
    st = CoinDcxParser().parse(text_pdf([rows]))
    assert st.ok, st.errors
    assert st.rows[0].amount_paise == 104_33 and st.rows[0].direction == "out"


CAS_SUMMARY = [
    [
        "Consolidated Account Summary",
        "As on 23-Nov-2026",
        "Email Id: someone@example.com The Consolidated Account Summary is brought to you by CAMS and KFintech",
        "Folio No. ISIN Scheme Name Cost Value Unit Balance NAV Date NAV Market Value Registrar",
        "1049841104 INF209K01VA3 B153GZ - Aditya Birla Sun Life Liquid Fund 1,36,764.990 303.888 22-Nov-2026 464.5666 1,41,176.21 CAMS",
        "- Growth-Direct Plan (Non-Demat)",
        "77721999885/0INF192K01CC7 105MSDGG - JM Flexi Cap Fund - (Direct) - 54,000.000 481.489 20-Nov-2026 119.9268 57,743.44 KFINTECH",
        "Growth Option (Non Demat)",
        "20579862 INF879O01175 PPCHFGZ - Parag Parikh Conservative 0.000 0.000 20-Nov-2026 16.1941 0.00 CAMS",
        "Hybrid Fund - Direct Plan Growth (Demat)",
        "Total 1,90,764.99 1,98,919.65",
        "Page 1 of 2",
    ]
]


def test_cams_cas_summary():
    from pfos.importers.investments import IndmoneyMfParser

    data = text_pdf(CAS_SUMMARY)
    p = IndmoneyMfParser()
    assert p.can_parse("Consolidated Account Summary ... CAMS and KFintech")
    st = p.parse(data)
    assert st.ok, st.errors
    assert st.kind == "snapshot" and st.period_to == date(2026, 11, 23)
    assert st.closing_paise == 190764_99 and len(st.holdings) == 2  # zero-balance folio dropped
    jm = [h for h in st.holdings if h["identifier"] == "INF192K01CC7"][0]
    assert jm["quantity"] == "481.489" and jm["current_paise"] == 57743_44 and "Growth Option" in jm["name"]


CAS_DETAILED = [
    [
        "Consolidated Account Statement",
        "01-Jan-2025 To 23-Nov-2026",
        "PORTFOLIO SUMMARY",
        "Aditya Birla Sun Life Mutual Fund 1,36,764.99 1,41,176.21",
        "PPFAS Mutual Fund 0.00 0.00",
        "Total 1,36,764.99 1,41,176.21",
        "Folio No: 1049841104      PAN: XXXXX0000X   KYC: OK PAN: OK",
        "Test Investor",
        "B153GZ-Aditya Birla Sun Life Liquid Fund - Growth-Direct Plan (Non-Demat) - ISIN: INF209K01VA3(Advisor: INZ000305337) Registrar : CAMS",
        "Nominee 1:     Nominee 2:",
        "                    Opening Unit Balance: 0.000",
        "08-Sep-2025 Purchase-BSE -        8,999.55 20.904 430.5128   20.904",
        "08-Sep-2025 *** Stamp Duty ***    0.45",
        "06-Oct-2025 Purchase-BSE -        8,999.55 20.807 432.5284   41.711",
        "06-Oct-2025 *** Stamp Duty ***    0.45",
        "06-Nov-2025 Purchase-BSE -        8,999.55 20.707 434.6119   62.418",
        "06-Nov-2025 *** Stamp Duty ***    0.45",
        "07-Dec-2025 Purchase-BSE -        8,999.55 20.603 436.8025   83.021",
        "07-Dec-2025 *** Stamp Duty ***    0.45",
        "06-Jan-2026 Purchase-BSE -        8,999.55 20.502 438.9545   103.523",
        "06-Jan-2026 *** Stamp Duty ***    0.45",
        "08-Mar-2026 Purchase - SIP-BSE - Instalment No - 1 19,999.00 45.111 443.3266 148.634",
        "08-Mar-2026 *** Stamp Duty ***    1.00",
        "06-May-2026 Purchase - SIP-BSE - Instalment No - 3/960 19,999.00 44.590 448.5131 193.224",
        "06-May-2026 *** Stamp Duty ***    1.00",
        "31-May-2026 Normal Purchase-BSE - 19,999.00 44.415 450.2773   237.639",
        "31-May-2026 *** Stamp Duty ***    1.00",
        "06-Jul-2026 Purchase - SIP-BSE - Instalment No - 5/960 19,999.00 44.072 453.7771 281.711",
        "06-Jul-2026 *** Stamp Duty ***    1.00",
        "06-Aug-2026 Purchase - SIP-BSE - Instalment No - 6/960 19,999.00 43.839 456.1905 325.550",
        "06-Aug-2026 *** Stamp Duty ***    1.00",
        "07-Sep-2026 Purchase - SIP-BSE - Instalment No - 7/960 19,999.00 43.583 458.8704 369.133",
        "07-Sep-2026 *** Stamp Duty ***    1.00",
        "08-Sep-2026 ***Terminated***",
        "23-Sep-2026 Redemption - ELECTRONIC PAYMENT-BSE - - 089584099 (30,011.54) (65.245) 459.9823 303.888",
        "Closing Unit Balance: 303.888 NAV on 22-Nov-2026: INR 464.5666 Total Cost Value: 1,36,764.99 Market Value on 22-Nov-2026: INR 1,41,176.21",
        "Folio No: 20579862          PAN: XXXXX0000X   PAN: OK",
        "Test Investor",
        "PPCHFGZ-Parag Parikh Conservative Hybrid Fund - Direct Plan Growth (Demat) - ISIN: INF879O01175(Advisor: INZ000305337) Registrar : CAMS",
        "                    Opening Unit Balance: 0.000",
        "21-Aug-2026 Purchase              1,49,992.50 9,298.285 16.1312 9,298.285",
        "21-Aug-2026 *** Stamp Duty ***    7.50",
        "09-Oct-2026 Redemption - Electronic Payment - 2009674536 (1,32,372.24) (8,368.456) 15.8180 929.829",
        "09-Oct-2026 Redemption - Electronic Payment - 2009674536 (14,856.62) (929.829) 15.9778 0.000",
        "Closing Unit Balance: 0.000 NAV on 20-Nov-2026: INR 16.1941 Total Cost Value: 0.00 Market Value on 20-Nov-2026: INR 0.00",
    ]
]


def test_cams_cas_detailed():
    """D80: purchases + stamp duty in, redemptions out at FIFO cost; balance = CAS Total Cost Value."""
    from pfos.importers.investments import IndmoneyMfParser

    p = IndmoneyMfParser()
    assert p.can_parse("Consolidated   Account   Statement 01-Jan-2025 ... Opening Unit Balance: 0.000")
    st = p.parse(text_pdf(CAS_DETAILED, font_size=6))
    assert st.ok, st.errors
    assert st.kind == "statement" and st.opening_paise == 0 and st.closing_paise == 136764_99
    assert sum(r.direction == "in" for r in st.rows) == 12 and st.rows[0].amount_paise == 9000_00
    sells = [r for r in st.rows if r.direction == "out"]
    assert len(sells) == 3 and all(r.extra["txn_type"] == "investment_withdrawal" for r in sells)
    assert sum(r.amount_paise for r in sells if "Parag" in r.narration) == 150000_00  # fully sold → all cost out
    assert [h["identifier"] for h in st.holdings] == ["INF209K01VA3"]
    assert st.holdings[0]["current_paise"] == 141176_21
