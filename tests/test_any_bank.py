"""Any bank, any card, any currency: the general readers, accounts in other currencies, typed balances."""

from datetime import date

import pytest
from tests.pdfgen import text_pdf

from pfos.importers import registry
from pfos.importers.base import ParseError
from pfos.importers.files import CSV, PDF, OpenedFile
from pfos.importers.generic_pdf import amount_of
from pfos.ledger import fx

UCO = [
    "UCO BANK                         STATEMENT OF ACCOUNT",
    "Account Number: XXXXXXXX1234     Branch: Example Branch",
    "Date        Particulars                              Withdrawals   Deposits      Balance",
    "            Opening Balance                                                    25,000.00",
    "02/10/2026  UPI/DR/700000000001/GROCER/x                  1,250.00               23,750.00",
    "05/10/2026  NEFT CR ACME SALARY                                       60,000.00  83,750.00",
    "            OCTOBER PAY",
    "09/10/2026  ATM WDL CASH                                  5,000.00               78,750.00",
    "            Closing Balance                                                    78,750.00",
]

CANADA = [
    "EXAMPLE BANK OF CANADA - CHEQUING STATEMENT",
    "Date          Description                      Withdrawals   Deposits     Balance",
    "              Opening balance                                            $2,000.00",
    "Oct 3, 2026   E-TRANSFER RENT                  $1,200.00                  $800.00",
    "Oct 15, 2026  PAYROLL DEPOSIT                                $3,500.00  $4,300.00",
    "Oct 20, 2026  COFFEE SHOP                          $4.75                 $4,295.25",
]

CARD = [
    "ANY BANK CREDIT CARD STATEMENT",
    "Statement period: 01/11/2026 to 30/11/2026",
    "Date        Transaction details                      Amount",
    "03/11/2026  BIG BAZAAR MUMBAI                        2,340.00",
    "07/11/2026  PAYMENT RECEIVED - THANK YOU              5,000.00 Cr",
    "12/11/2026  FLIGHT BOOKING                          12,999.00",
    "Total purchases                                     15,339.00",
    "Total payments & credits                             5,000.00",
]


def test_amount_tokens_in_any_currency():
    assert amount_of("1,23,456.78") == (12345678, "")
    assert amount_of("$1,234.56") == (123456, "")
    assert amount_of("727.04Cr") == (72704, "cr")
    assert amount_of("(45.00)") == (-4500, "")
    assert fx.to_inr(10000, fx.parse_rate("61.20")) == 612000  # C$100 at ₹61.20
    assert fx.fmt(123456, "CAD") == "C$1,234.56"


def test_any_indian_bank_pdf_is_read_and_every_row_checked():
    st = registry.parse("generic_bank", OpenedFile(PDF, text_pdf([UCO]), False))
    assert st.ok, st.errors
    assert st.opening_paise == 25000_00 and st.closing_paise == 78750_00
    assert [(r.date, r.direction, r.amount_paise) for r in st.rows] == [
        (date(2026, 10, 2), "out", 1250_00),
        (date(2026, 10, 5), "in", 60000_00),
        (date(2026, 10, 9), "out", 5000_00),
    ]
    assert "OCTOBER PAY" in st.rows[1].narration  # wrapped narration joined


def test_a_canadian_bank_pdf_in_dollars():
    st = registry.parse("generic_bank", OpenedFile(PDF, text_pdf([CANADA]), False))
    assert st.ok, st.errors
    assert st.opening_paise == 2000_00 and [r.direction for r in st.rows] == ["out", "in", "out"]
    assert st.rows[2].amount_paise == 475 and st.rows[0].date == date(2026, 10, 3)


def test_any_credit_card_pdf_with_totals_checked():
    st = registry.parse("generic_card", OpenedFile(PDF, text_pdf([CARD]), False))
    assert st.ok, st.errors and st.liability
    assert [(r.direction, r.amount_paise) for r in st.rows] == [("out", 2340_00), ("in", 5000_00), ("out", 12999_00)]
    assert st.total_debit_paise == 15339_00
    assert (st.period_from, st.period_to) == (date(2026, 11, 1), date(2026, 11, 30))  # printed period, not row dates


def test_a_wrong_reading_is_reported_not_imported():
    bad = [*UCO[:-1], "            Closing Balance                                                    99,999.00"]
    st = registry.parse("generic_bank", OpenedFile(PDF, text_pdf([bad]), False))
    assert not st.ok and any("closing balance" in e for e in st.errors)


def test_canadian_csv_export():
    data = (
        b"Date,Description,Withdrawals,Deposits,Balance\n"
        b"2026-10-03,E-TRANSFER RENT,$1200.00,,$800.00\n"
        b"2026-10-15,PAYROLL DEPOSIT,,$3500.00,$4300.00\n"
    )
    st = registry.parse("generic_bank", OpenedFile(CSV, data, False))
    assert st.ok, st.errors
    assert st.opening_paise == 2000_00 and [r.direction for r in st.rows] == ["out", "in"]


def test_card_csv_payments_are_negative():
    data = b"Transaction Date,Description,Amount\n03/11/2026,BIG BAZAAR,2340.00\n07/11/2026,PAYMENT,-5000.00\n"
    st = registry.parse("generic_card", OpenedFile(CSV, data, False))
    assert [r.direction for r in st.rows] == ["out", "in"] and st.liability


def test_a_page_with_no_rows_says_what_to_do():
    with pytest.raises(ParseError, match="CSV or Excel"):
        registry.parse("generic_bank", OpenedFile(PDF, text_pdf([["Just a letter, no table."]]), False))
