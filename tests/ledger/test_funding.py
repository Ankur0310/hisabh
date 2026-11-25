from datetime import date

from pfos.match.funding import (
    BEFORE_BANK,
    BEFORE_CARD,
    CLEARING,
    OWN_UNTRACKED,
    UNCLASSIFIED,
    History,
    Line,
    Reason,
    route,
)

H = History(first_bank_date=date(2025, 4, 1), first_card_date={"SBM": date(2026, 6, 1), "SBI Card": date(2026, 9, 1)})


def bank(txn_type, direction, text, day=date(2026, 5, 1), payee=""):
    return Line(day, "bank", "sbi_bank", txn_type, direction, text, payee)


def test_bank_top_ups_and_withdrawals_go_to_the_platform_wallet():
    assert route(bank("investment", "out", "UPI/DR/1/INDMONEY/YESB/x"), H).account == "Assets:Invest:Wallet:INDmoney"
    assert route(bank("investment", "out", "UPI/DR/2/INDstocks Pvt/x"), H).account == "Assets:Invest:Wallet:INDmoney"
    assert (
        route(bank("investment_withdrawal", "in", "NEFT*HDFC*INDIAN CLEARING CORP"), H).account
        == "Assets:Invest:Wallet:INDmoney"
    )
    assert route(bank("investment", "out", "UPI/DR/3/FINZOOMERS/x"), H).account == "Assets:Invest:Wallet:INDmoneyUS"
    assert route(bank("investment", "out", "UPI/DR/4/COINDCX/x"), H).account == "Assets:Invest:Wallet:CoinDCX"


def test_platform_buys_draw_on_their_wallet_unless_before_bank_history():
    buy = Line(date(2026, 5, 2), "investment", "indmoney_mf", "investment", "in", "PURCHASE")
    assert route(buy, H).account == "Assets:Invest:Wallet:INDmoney"
    old = Line(date(2025, 2, 1), "investment", "indmoney_mf", "investment", "in", "SIP")
    assert route(old, H).account == BEFORE_BANK
    crypto = Line(date(2026, 5, 2), "crypto", "coindcx", "investment", "in", "BUY BTC")
    assert route(crypto, H).account == "Assets:Invest:Wallet:CoinDCX"


def test_card_bills_before_card_history_are_history_not_errors():
    early = bank("transfer", "out", "UPI/DR/5/SBM BANK/x", day=date(2026, 1, 10))
    r = route(early, H)
    assert r.account == BEFORE_CARD and r.reason is Reason.BEFORE_CARD
    late = bank("transfer", "out", "UPI/DR/6/SBM BANK/x", day=date(2026, 7, 10))
    assert route(late, H) == route(late, H) and route(late, H).reason is Reason.CARD_UNMATCHED
    assert route(late, H).account == CLEARING


def test_own_untracked_account_unknown_transfer_and_unclassified():
    own = bank("transfer", "out", "IMPS/1/ASHA VERMA/FDRL", payee="ASHA VE")
    assert route(own, H, lambda p: p.startswith("ASHA V")).account == OWN_UNTRACKED
    stranger = bank("transfer", "out", "IMPS/1/SOMEONE/x", payee="SOMEONE")
    assert route(stranger, H, lambda p: False).reason is Reason.TRANSFER_UNKNOWN
    assert route(bank("unclassified", "in", "UPI/CR/???"), H).account == UNCLASSIFIED
    assert route(bank("investment", "out", "UPI/DR/7/RANDOM MERCHANT"), H).reason is Reason.PLATFORM_UNKNOWN
