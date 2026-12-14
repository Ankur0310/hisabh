"""A card bill paid from the bank to any issuer is money moving between your own accounts, not spending: the card's
purchases already count. Before, only SBM and SBI Card were known, and a UPI-paid HDFC or ICICI bill counted twice."""

import pytest

from pfos.tagging.builtin_rules import classify

RS_5000 = 500_000


@pytest.mark.parametrize(
    "narration",
    [
        "UPI/HDFC CREDIT CARD BILL PAYMENT",
        "UPI/DR/123/ICICI BANK CREDIT CARD/ICIC/x/Bill",
        "NEFT-AXIS CARD PAYMENT",
        "BBPS/KOTAK CREDIT CARD/REF123",
        "BIL/BPAY/000123/HDFC CC",
        "IB BILLPAY DR-HDFCCARD",
        "UPI/DR/9/ICICI CC PAYMENT/ICIC/x/UPI",
        "SBI CARD PAYMENT",  # the old rule still answers
    ],
)
def test_a_card_bill_from_the_bank_is_a_transfer(narration):
    assert classify(narration, "out", RS_5000, (), "bank").txn_type == "transfer"


@pytest.mark.parametrize(
    "narration",
    [
        "UPI/DR/1/SWIGGY/ICIC/upiswiggy/UPI",
        "POS 4111XXXX DEBIT CARD PAYMENT AMAZON",
        "UPI/DR/2/CARDAMOM CAFE/HDFC/x/UPI",
        "UPI/DR/3/RAHUL S/HDFC/rahul@okhdfc/UPI",
    ],
)
def test_ordinary_payments_stay_as_they_were(narration):
    assert classify(narration, "out", RS_5000, (), "bank").txn_type != "transfer"


def test_money_in_naming_a_card_is_not_a_bill_payment():
    assert classify("NEFT CR HDFC CREDIT CARD CASHBACK", "in", RS_5000, (), "bank").txn_type != "transfer"
