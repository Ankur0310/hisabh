"""Bank SMS: the payment is read from the shapes Indian banks use; anything else is ignored.
Every message here is invented (names, digits, references), written in the usual bank formats."""

from datetime import date, datetime

import pytest

from pfos.sms.parse import parse

AT = datetime(2026, 12, 3, 14, 30)


@pytest.mark.parametrize(
    ("sender", "body", "want"),
    [
        (
            "VM-HDFCBK",
            "Sent Rs.250.00\nFrom HDFC Bank A/C *4821\nTo SWIGGY\nOn 03/12/26\nRef 433812345678\n"
            "Not You?\nCall 18002586161/SMS BLOCK UPI to 7308080808",
            ("out", 250_00, "4821", "SWIGGY", "433812345678", date(2026, 12, 3)),
        ),
        (
            "JD-HDFCBK",
            "Spent Rs.1,299.00 On HDFC Bank Card 5531 At AMAZON PAY INDIA On 2026-12-02:19:04:11 "
            "Not You? To Block+Reissue Call 18002586161",
            ("out", 1299_00, "5531", "AMAZON PAY INDIA", "", date(2026, 12, 2)),
        ),
        (
            "AD-SBIUPI",
            "Dear UPI user A/C X7710 debited by 640.0 on date 01Dec26 trf to KAVYA RAO Refno 433700011122. "
            "If not u? call 1800111109. -SBI",
            ("out", 640_00, "7710", "KAVYA RAO", "433700011122", date(2026, 12, 1)),
        ),
        (
            "BZ-SBIINB",
            "Dear SBI User, your A/c X7710-credited by Rs.5000 on 30Nov26 transfer from ASHA VERMA "
            "Ref No 433611122233 -SBI",
            ("in", 5000_00, "7710", "ASHA VERMA", "433611122233", date(2026, 11, 30)),
        ),
        (
            "JM-ICICIT",
            "ICICI Bank Acct XX903 debited for Rs 349.00 on 02-Dec-26; ZEPTO MARKETPLACE credited. "
            "UPI:433799988877. Call 18002662 for dispute.",
            ("out", 349_00, "903", "ZEPTO MARKETPLACE", "433799988877", date(2026, 12, 2)),
        ),
        (
            "VK-ICICIT",
            "INR 2,450.00 spent using ICICI Bank Card XX6012 on 01-Dec-26 on BIGBASKET. Avl Limit: INR 1,12,300.50. "
            "If not you, call 1800 2662",
            ("out", 2450_00, "6012", "BIGBASKET", "", date(2026, 12, 1)),
        ),
        (
            "AX-AXISBK",
            "INR 120.00 debited\nA/c no. XX3307\n03-12-26, 09:12:40\nUPI/P2M/433855566677/CHAI POINT\n"
            "Not you? SMS BLOCKUPI Cust ID to 919951860002\nAxis Bank",
            ("out", 120_00, "3307", "CHAI POINT", "433855566677", date(2026, 12, 3)),
        ),
        (
            "VM-KOTAKB",
            "Received Rs.1500.00 in your Kotak Bank AC X2290 from kavya.rao@okaxis on 02-12-26.UPI Ref:433812300001.",
            ("in", 1500_00, "2290", "kavya.rao", "433812300001", date(2026, 12, 2)),
        ),
        (
            "VM-HDFCBK",
            "Rs.75000.00 credited to HDFC Bank A/c XX4821 on 01-12-26 by A/c linked to VPA payroll@acmebank "
            "(UPI Ref No 433600000001).",
            ("in", 75000_00, "4821", "payroll", "433600000001", date(2026, 12, 1)),
        ),
        (
            "JD-HDFCBK",
            "Refund of Rs.499.00 credited to your HDFC Bank Credit Card ending 5531 on 03-12-26 from MYNTRA.",
            ("in", 499_00, "5531", "MYNTRA", "", date(2026, 12, 3)),
        ),
    ],
)
def test_payments_are_read(sender, body, want):
    p = parse(sender, body, AT)
    assert p is not None
    assert (p.direction, p.amount_paise, p.last4, p.payee, p.reference, p.on) == want


def test_the_balance_is_not_the_amount():
    p = parse("VK-ICICIT", "INR 2,450.00 spent using ICICI Bank Card XX6012 on 01-Dec-26 on BIGBASKET. "
              "Avl Limit: INR 1,12,300.50.", AT)  # fmt: skip
    assert p and p.amount_paise == 2450_00 and p.balance_paise == 112300_50 and p.card


def test_the_vpa_is_kept():
    p = parse("VM-KOTAKB", "Sent Rs.80.00 from Kotak Bank AC X2290 to chaiwala@ybl on 03-12-26.UPI Ref 433812300002.",
              AT)  # fmt: skip
    assert p and p.vpa == "chaiwala@ybl" and p.payee == "chaiwala"


def test_a_date_far_from_the_sms_is_not_trusted():
    p = parse("VM-HDFCBK", "Sent Rs.10.00 From HDFC Bank A/C *4821 To SHOP On 03/12/19 Ref 433812345679", AT)
    assert p and p.on == AT.date()  # 2019 next to a message from 2026: a typo or a reference, so the SMS day


@pytest.mark.parametrize(
    "body",
    [
        "123456 is your OTP for a transaction of Rs.2,000.00 at AMAZON on HDFC Bank Card 5531. Do not share it.",
        "Your HDFC Bank Credit Card 5531 statement: Total due Rs.12,450.00, minimum due Rs.620.00, due on 15-12-26.",
        "Rs.1,499.00 will be debited from A/c XX4821 on 05-12-26 towards NETFLIX autopay mandate.",
        "KAVYA RAO has requested Rs.500.00 from you on UPI. Pay or decline in your UPI app.",
        "Your UPI payment of Rs.250.00 to SWIGGY failed. Any amount debited will be refunded.",
        "Transaction of Rs 2,450.00 on ICICI Bank Card XX6012 has been declined due to insufficient limit.",
        "Avl bal in A/c XX4821 is Rs.45,230.10 as on 03-12-26.",
        "Get a pre-approved personal loan of Rs.5,00,000 at 10.5%. Apply now!",
        "Reminder: your EMI of Rs.12,000 is due on 05-12-26 for loan A/c XX1188.",
        "Hello! Your order will arrive today.",
    ],
)
def test_not_payments_are_ignored(body):
    assert parse("VM-HDFCBK", body, AT) is None


def test_a_currency_sign_without_digits_is_not_an_amount():
    p = parse("VM-HDFCBK", "Rs., Sent Rs.250.00 From HDFC Bank A/C *4821 To SWIGGY On 03/12/26 Ref 433812345678", AT)
    assert p and p.amount_paise == 250_00
    assert parse("VM-HDFCBK", "Your A/c XX4821 debited by Rs., see details.", AT) is None
