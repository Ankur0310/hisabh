"""Loans: EMIs from any account are found by the loan number's last digits (or a payee rule) and split
into interest and principal; rate changes and the lender's own figure are honoured; nothing is lost
when the ledger is rebuilt."""

from datetime import date
from fractions import Fraction

from sqlalchemy import select

from pfos.db.ledger_tables import LoanRow, RoutingRuleRow
from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.ledger.loan_schedule import Event, Payment, financial_year, project, run
from pfos.legacy import v0
from pfos.match import waiting
from pfos.services import ledger_sync, loans
from pfos.store import ledger as store

LAKH = 100_000 * 100  # paise


def _interest(owed, bp, days):
    return round(Fraction(owed * bp * days, 10_000 * 365))


# ---------------------------------------------------------------- the arithmetic
def test_payment_pays_interest_first_then_principal():
    res = run(date(2026, 1, 1), 20 * LAKH, 900, [], [Payment(date(2026, 2, 5), 1, 2_500_000)])
    i = _interest(20 * LAKH, 900, 35)
    assert res.splits[0].interest == i and res.splits[0].principal == 2_500_000 - i
    assert res.owed == 20 * LAKH - (2_500_000 - i)


def test_small_payment_leaves_interest_for_the_next_one():
    res = run(
        date(2026, 1, 1),
        20 * LAKH,
        900,
        [],
        [Payment(date(2026, 2, 1), 1, 100_000), Payment(date(2026, 3, 1), 2, 5_000_000)],
    )
    first, second = res.splits
    assert first.principal == 0 and first.interest == 100_000
    due = _interest(20 * LAKH, 900, 31) - 100_000 + _interest(20 * LAKH, 900, 28)
    assert second.interest == due and second.principal == 5_000_000 - due


def test_rate_change_and_lender_figure():
    events = [Event(date(2026, 1, 16), "rate", 1200), Event(date(2026, 3, 1), "balance", 19 * LAKH)]
    res = run(date(2026, 1, 1), 20 * LAKH, 900, events, [Payment(date(2026, 2, 1), 1, 2_500_000)])
    i = _interest(20 * LAKH, 900, 15) + _interest(20 * LAKH, 1200, 16)
    assert abs(res.splits[0].interest - i) <= 1
    owed_after = 20 * LAKH - (2_500_000 - res.splits[0].interest)
    worked_out = owed_after + _interest(owed_after, 1200, 28)
    assert res.adjustments[0].amount == 19 * LAKH - worked_out and res.owed == 19 * LAKH


def test_payment_before_the_start_and_more_borrowed():
    res = run(
        date(2026, 1, 1),
        10 * LAKH,
        900,
        [],
        [Payment(date(2025, 12, 5), 1, 25_000_00), Payment(date(2026, 1, 1), 2, -5 * LAKH)],
    )
    assert res.splits[0].before_start and res.owed == 15 * LAKH


def test_loan_number_matching():
    assert loans.same_number("000000048213", "48213") and loans.same_number("48213", "0000048213")
    assert not loans.same_number("4821", "0000048213") and not loans.same_number("48213999", "48213")
    assert not loans.same_number("8213", "48213") and loans.same_number("4821", "4821")


def test_projection_matches_a_standard_emi():
    # 1 lakh at 12% for 12 months: EMI 8,884.88
    p = project(1 * LAKH, 1200, 888_488, date(2026, 1, 5))
    assert p is not None and p.emis_left == 12 and p.last_emi == date(2026, 12, 5)
    assert project(10 * LAKH, 1200, 5_000_00, date(2026, 1, 5)) is None  # never covers the interest
    assert financial_year(date(2026, 3, 31)) == "FY 2025-26" and financial_year(date(2026, 4, 1)) == "FY 2026-27"


# ---------------------------------------------------------------- in the app
def _setup(s):
    bank = Account(
        name="Test savings",
        kind="bank",
        source_parser="generic_bank",
        opening_balance_paise=50 * LAKH,
        opening_date=date(2025, 11, 1),
    )
    card = Account(
        name="Test card",
        kind="credit_card",
        source_parser="generic_card",
        opening_balance_paise=0,
        opening_date=date(2025, 11, 1),
    )
    s.add_all([bank, card])
    s.flush()
    loan = loans.create(s, "Education loan", "SBI", "0000048213", 20 * LAKH, date(2026, 1, 1), 900, 25_000_00)
    rows = [
        (bank, date(2025, 12, 5), "ACH D- SBI EDU LOAN 0000048213", "transfer", ""),  # before the amount owed
        (bank, date(2026, 2, 5), "ACH D- SBI EDU LOAN 0000048213", "expense", ""),
        (card, date(2026, 3, 5), "SBI LOAN EMI 48213 AUTOPAY", "expense", ""),  # from a card: any account
        (bank, date(2026, 4, 5), "NEFT TO SBI LOANS", "transfer", "SBILOANS"),  # no digits: a payee rule
        (bank, date(2026, 2, 7), "UPI 4821 TEA STALL", "expense", ""),  # 4821 is not 48213
    ]
    for acct, day, text, typ, key in rows:
        s.add(
            Transaction(
                account_id=acct.id,
                date=day,
                amount_paise=25_000_00 if "TEA" not in text else 2_000,
                direction="out",
                txn_type=typ,
                raw_narration=text,
                description=text,
                counterparty_key=key or None,
                tag_source="rule",
            )
        )
    s.add(RoutingRuleRow(counterparty_key="SBILOANS", direction="out", target_code=loans.code_of(loan), label="EMI"))
    s.flush()
    v0.convert(s)
    return loan


def test_emis_from_any_account_are_split_and_shown(logged_in):
    with session_scope() as s:
        loan = _setup(s)
        aid, code = loan.id, loans.code_of(loan)
    with session_scope() as s:
        sm = loans.summary(s, aid)
        assert sm is not None and sm.payments == 3  # Feb (bank), Mar (card), Apr (payee rule); not Dec, not tea
        expect = run(
            date(2026, 1, 1),
            20 * LAKH,
            900,
            [],
            [
                Payment(date(2026, 2, 5), 1, 25_000_00),
                Payment(date(2026, 3, 5), 2, 25_000_00),
                Payment(date(2026, 4, 5), 3, 25_000_00),
            ],
        )
        assert sm.interest_paid == sum(x.interest for x in expect.splits)
        assert sm.owed_now == expect.owed == 20 * LAKH - sm.principal_paid
        assert dict(sm.interest_by_fy) == {
            "FY 2025-26": expect.splits[0].interest + expect.splits[1].interest,
            "FY 2026-27": expect.splits[2].interest,
        }
        assert sm.projection is not None and sm.projection.emis_left > 0
        assert all(p.ok for p in v0.parity(s)), "accounts with statements still match them"
        assert not store.unbalanced_entries(s)
        g = waiting.Group("SOMEONE", "out", "")
        assert any(o.code == code and "EMI or payment for my Education loan" in o.label for o in waiting.options(s, g))

    page = logged_in.get("/money?acct=" + code).text
    assert "Owed now" in page and "Interest paid" in page and "FY 2025-26" in page and "plus ₹" in page
    assert "Section 80E" in page
    bank_page = logged_in.get("/money?acct=" + "Assets:Bank:Test savings").text
    assert "EMI, Education loan" in bank_page
    today = logged_in.get("/?month=2026-02").text
    assert "Loan repaid" in today and "Loan interest" in today


def test_rate_change_and_lender_figure_rebuild_the_split(logged_in):
    with session_scope() as s:
        loan = _setup(s)
        aid = loan.id
        ledger_sync.ensure_fresh(s)  # adopt this ledger
        before = loans.summary(s, aid)
    r = logged_in.post(f"/loans/{aid}/event", data={"kind": "rate", "on": "2026-03-01", "value": "12"})
    assert r.status_code == 200 and "New rate saved" in r.text  # followed to Money, which rebuilt first
    with session_scope() as s:
        after = loans.summary(s, aid)
        assert after.interest_paid > before.interest_paid and after.rate_bp == 1200
    logged_in.post(f"/loans/{aid}/event", data={"kind": "balance", "on": "2026-04-30", "value": "1950000"})
    with session_scope() as s:
        sm = loans.summary(s, aid)
        assert sm.owed_now == 19_50_000_00 and sm.adjusted != 0
    logged_in.post(f"/loans/{aid}/terms", data={"digits": "", "rate": "9", "emi": "25000"})
    with session_scope() as s:  # without the digits only the payee-rule payment is still the loan's
        logged_in.get("/money")
        assert loans.summary(s, aid).payments == 1


def test_add_a_loan_in_setup_and_from_money(client):
    client.post("/setup", data={"name": "Asha Verma", "pin": "4321", "confirm": "4321"})
    client.post("/welcome/tour")
    assert "A loan you are repaying" in client.get("/welcome/accounts").text
    client.post(
        "/welcome/accounts",
        data={
            "pick": ["sbi"],
            "l_name_0": "Education loan",
            "l_lender_0": "SBI",
            "l_digits_0": "48213",
            "l_owed_0": "20,00,000",
            "l_date_0": "2026-01-01",
            "l_rate_0": "9.25%",
            "l_emi_0": "25000",
        },
    )
    with session_scope() as s:
        a = s.scalar(select(Account).where(Account.kind == "loan"))
        lr = s.scalar(select(LoanRow))
        assert a.opening_balance_paise == 20 * LAKH and lr.ref_digits == "48213" and lr.rate_bp == 925
    bad = client.post("/loans/new", data={"name": "Car loan", "owed": "abc"})
    assert "Enter the amount owed as a number" in bad.text
