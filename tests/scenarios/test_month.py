"""Scenario suite: one made-up person (Asha) through a full month of real-life money flows.

Each test is one flow, written in plain words, with the exact postings and balances expected.
The last test plays the whole month in one book and checks every final number.
Amounts are paise: 1000_00 = Rs 1,000.00. The plain-words version is in SCENARIOS.md.
"""

from datetime import date

from pfos.ledger import Alias, AliasKind, Entry, Person, Posting, match_person
from pfos.ledger.accounts import receivable_code
from pfos.ledger.obligations import write_off_entry
from pfos.ledger.people import AUTO_LINK

from .book import SBI, Book

CARD_SBI = "Liabilities:Card:SBI"
CARD_ZET = "Liabilities:Card:ZET"
STOCKS = "Assets:Invest:IndianStocks"
US = "Assets:Invest:USStocks"
RENT = "Expenses:Housing:Rent"
COOK = "Expenses:Household:Cook"
DINING = "Expenses:Food:Dining"
DELIVERY = "Expenses:Food:Delivery"


def d(day: int) -> date:
    return date(2026, 12, day)


def lines(e: Entry) -> dict[str, int]:
    out: dict[str, int] = {}
    for p in e.postings:
        out[p.account] = out.get(p.account, 0) + p.amount_paise
    return out


# --- 1. Salary ---------------------------------------------------------------------------
def test_salary_comes_in():
    """Rs 1,00,000 salary by NEFT: bank goes up, Salary income goes up. Nothing else changes."""
    b = Book()
    e = b.add(Entry(d(1), "NEFT ACME PVT LTD salary", (Posting(SBI, 100000_00), Posting("Income:Salary", -100000_00))))
    assert lines(e) == {SBI: 100000_00, "Income:Salary": -100000_00}
    assert b.shown(SBI) == 100000_00 and b.shown("Income:Salary") == 100000_00


# --- 2. Rent shared with two flatmates -------------------------------------------------------
def test_rent_paid_by_me_shared_three_ways():
    """I pay Rs 21,000 rent. My share Rs 7,000 is Rent; each flatmate owes me Rs 7,000."""
    b = Book()
    e = b.split_bill(d(2), "Rent December", 21000_00, ["rahul", "priya"], RENT)
    assert lines(e) == {
        SBI: -21000_00,
        RENT: 7000_00,
        receivable_code("rahul"): 7000_00,
        receivable_code("priya"): 7000_00,
    }
    assert b.owed_by("rahul") == b.owed_by("priya") == 7000_00
    b.check_consistent()


# --- 3. Cook shared with one flatmate --------------------------------------------------------
def test_cook_paid_by_me_shared_two_ways():
    """I pay the cook Rs 2,000, shared with Rahul. My Rs 1,000 is Household; Rahul owes Rs 1,000."""
    b = Book()
    e = b.split_bill(d(3), "Cook salary", 2000_00, ["rahul"], COOK)
    assert lines(e) == {SBI: -2000_00, COOK: 1000_00, receivable_code("rahul"): 1000_00}


# --- 4. Flatmates pay back: one payment for two bills, and a part payment ---------------------
def test_flatmates_pay_back_in_their_own_way():
    """Rahul sends Rs 8,000 once for rent + cook. Priya sends Rs 4,000 now and Rs 3,000 later."""
    b = Book()
    b.split_bill(d(2), "Rent", 21000_00, ["rahul", "priya"], RENT)
    b.split_bill(d(3), "Cook", 2000_00, ["rahul"], COOK)

    r = b.receive(d(6), "rahul", 8000_00)
    assert [a.amount_paise for a in r.allocations] == [7000_00, 1000_00]  # rent first (older), then cook
    assert b.owed_by("rahul") == 0

    b.receive(d(7), "priya", 4000_00)
    assert b.owed_by("priya") == 3000_00  # part paid, stays open
    b.receive(d(15), "priya", 3000_00)
    assert b.owed_by("priya") == 0

    assert b.shown(RENT) == 7000_00 and b.shown(COOK) == 1000_00  # my spend never changed
    b.check_consistent()


# --- 5. Card spend and bill payment ------------------------------------------------------------
def test_card_spend_then_bill_paid_from_bank():
    """Swiggy Rs 450 on the ZET card, then the Rs 450 bill paid from SBI. Spend counted once."""
    b = Book()
    b.add(Entry(d(5), "Swiggy on ZET", (Posting(DELIVERY, 450_00), Posting(CARD_ZET, -450_00))))
    assert b.shown(CARD_ZET) == 450_00  # I owe the card
    b.add(Entry(d(15), "ZET bill from SBI", (Posting(CARD_ZET, 450_00), Posting(SBI, -450_00))))
    assert b.shown(CARD_ZET) == 0
    assert b.shown(DELIVERY) == 450_00  # the bill payment is not a second spend


# --- 6. Friend uses my credit card, pays back less, cashback covers the rest -------------------
def test_friend_uses_my_card_pays_16k_cashback_clears_last_1k():
    """Abhay spends Rs 17,000 on my SBI card. He pays me Rs 16,000.
    Until the Rs 1,000 cashback arrives, Abhay owes Rs 1,000. The cashback clears it (agreed)."""
    b = Book()
    e = b.lend_card(d(7), "Abhay used my SBI card", "abhay", 17000_00, CARD_SBI)
    assert lines(e) == {receivable_code("abhay"): 17000_00, CARD_SBI: -17000_00}
    assert b.shown(CARD_SBI) == 17000_00 and b.owed_by("abhay") == 17000_00
    assert all(not a.startswith("Expenses") for p in b.entries for a in lines(p))  # not my spending

    b.receive(d(12), "abhay", 16000_00)
    assert b.owed_by("abhay") == 1000_00  # still shows as owed

    b.add(
        Entry(
            d(16),
            "SBI card cashback for Abhay",
            (Posting(CARD_SBI, 1000_00), Posting(receivable_code("abhay"), -1000_00)),
        )
    )
    b.reduce_owed("abhay", 1000_00)
    assert b.owed_by("abhay") == 0
    assert b.shown(CARD_SBI) == 16000_00  # still to pay the card, with Abhay's Rs 16,000
    b.check_consistent()


# --- 7. Investment with a platform fee ----------------------------------------------------------
def test_investment_gap_goes_to_fees():
    """Rs 10,000 leaves SBI, Rs 9,990 arrives at INDmoney: the Rs 10 gap is a platform fee."""
    b = Book()
    e = b.add(
        Entry(
            d(10),
            "INDmoney add money",
            (Posting(STOCKS, 9990_00), Posting("Expenses:Fees:Platform", 10_00), Posting(SBI, -10000_00)),
        )
    )
    assert lines(e)["Expenses:Fees:Platform"] == 10_00
    assert b.shown(STOCKS) == 9990_00


# --- 8. Money to US stocks: rate used, conversion cost, later FX gain ----------------------------
def test_us_transfer_keeps_rate_and_tracks_fx_separately():
    """Rs 10,000 becomes $115. At the market rate Rs 86.50, $115 is Rs 9,947.50, so Rs 52.50 is
    conversion cost. At month end the rate is Rs 87.50: $115 is worth Rs 10,062.50, a Rs 115 FX gain
    that is kept apart from share gains."""
    b = Book()
    buy = b.add(
        Entry(
            d(12),
            "INR to USD for US stocks",
            (
                Posting(US, 9947_50, currency="USD", foreign_amount_minor=115_00, fx_rate_micro=86_500_000),
                Posting("Expenses:Fees:FXConversion", 52_50),
                Posting(SBI, -10000_00),
            ),
        )
    )
    usd = next(p for p in buy.postings if p.account == US)
    assert usd.foreign_amount_minor == 115_00 and usd.fx_rate_micro == 86_500_000
    assert 115 * 86_500_000 // 1_000_000 * 100 + 50 == 9947_50  # $115 x 86.50 = Rs 9,947.50

    b.add(
        Entry(
            d(31),
            "USD revaluation at 87.50",
            (Posting(US, 115_00, memo="revaluation"), Posting("Income:FXGain", -115_00)),
            "system",
        )
    )
    assert b.shown(US) == 10062_50 and b.shown("Income:FXGain") == 115_00


# --- 9. IPO: allotted at issue price, listing gain not booked, sale books short-term gain ---------
def test_ipo_unrealised_then_booked_on_sale():
    """Apply Rs 15,000, allotted at issue price. It lists higher: still Rs 15,000 at cost, nothing booked.
    Sold for Rs 18,000: Rs 3,000 short-term gain is booked."""
    b = Book()
    b.add(Entry(d(14), "IPO application allotted", (Posting(STOCKS, 15000_00), Posting(SBI, -15000_00))))
    assert b.shown(STOCKS) == 15000_00  # listing-day rise is market value, not a ledger entry
    b.add(
        Entry(
            d(20),
            "Sold IPO shares",
            (Posting(SBI, 18000_00), Posting(STOCKS, -15000_00), Posting("Income:CapitalGains:ShortTerm", -3000_00)),
        )
    )
    assert b.shown(STOCKS) == 0 and b.shown("Income:CapitalGains:ShortTerm") == 3000_00


# --- 10. One friend, two names on statements -------------------------------------------------------
def test_friend_with_two_names_is_one_person():
    """Abhay pays once from abhay.g@okaxis and once as 'ABHA'. Same UPI id links on its own;
    the cut-off name is asked once (not auto-linked), then both payments land on Abhay."""
    abhay = Person("abhay", "Abhay", [Alias(AliasKind.UPI, "abhay.g@okaxis"), Alias(AliasKind.NAME, "ABHAY G")])
    first = match_person(Alias(AliasKind.UPI, "abhay.g@okaxis"), [abhay])
    second = match_person(Alias(AliasKind.NAME, "ABHA"), [abhay])
    assert first and first.person_key == "abhay" and first.score >= AUTO_LINK
    assert second and second.person_key == "abhay" and second.score < AUTO_LINK  # ask once
    abhay.add_alias(Alias(AliasKind.NAME, "ABHA"))  # the answer becomes an alias
    again = match_person(Alias(AliasKind.NAME, "ABHA"), [abhay])
    assert again and again.score >= 0.9


# --- 11. Refund after a split -----------------------------------------------------------------------
def test_refund_after_split_is_shared_the_same_way():
    """Dinner Rs 3,000 split 3 ways; the restaurant refunds Rs 300. Each share drops Rs 100:
    my dining becomes Rs 900 and each friend now owes Rs 900."""
    b = Book()
    b.split_bill(d(8), "Dinner at Toit", 3000_00, ["rahul", "priya"], DINING)
    b.add(
        Entry(
            d(9),
            "Toit refund",
            (
                Posting(SBI, 300_00),
                Posting(DINING, -100_00),
                Posting(receivable_code("rahul"), -100_00),
                Posting(receivable_code("priya"), -100_00),
            ),
        )
    )
    b.reduce_owed("rahul", 100_00)
    b.reduce_owed("priya", 100_00)
    assert b.shown(DINING) == 900_00 and b.owed_by("rahul") == b.owed_by("priya") == 900_00
    b.check_consistent()


# --- 12. Overpayment and never paid -----------------------------------------------------------------
def test_overpayment_becomes_money_i_owe_back():
    """Rahul owes Rs 1,000 but sends Rs 1,200: he is clear, and I now owe him Rs 200."""
    b = Book()
    b.split_bill(d(3), "Cook", 2000_00, ["rahul"], COOK)
    r = b.receive(d(4), "rahul", 1200_00)
    assert r.overpayment_paise == 200_00 and b.owed_by("rahul") == 0
    assert b.shown("Liabilities:Payable:rahul") == 200_00


def test_never_paid_is_written_off_as_a_gift():
    """Priya's Rs 1,000 share is never paid; after a while I write it off as a gift."""
    b = Book()
    b.split_bill(d(8), "Dinner", 2000_00, ["priya"], DINING)
    b.add(write_off_entry(date(2027, 2, 1), "priya", 1000_00, "birthday treat"))
    next(o for o in b.obligations if o.person == "priya").write_off("birthday treat")
    assert b.owed_by("priya") == 0 and b.shown("Expenses:Gifts") == 1000_00
    b.check_consistent()


# --- The whole month in one book -------------------------------------------------------------------
def test_whole_month_adds_up():
    b = Book()
    b.add(Entry(d(1), "Opening balance", (Posting(SBI, 50000_00), Posting("Equity:Opening", -50000_00)), "system"))
    b.add(Entry(d(1), "Salary", (Posting(SBI, 100000_00), Posting("Income:Salary", -100000_00))))
    b.split_bill(d(2), "Rent", 21000_00, ["rahul", "priya"], RENT)
    b.split_bill(d(3), "Cook", 2000_00, ["rahul"], COOK)
    b.add(Entry(d(5), "Swiggy on ZET", (Posting(DELIVERY, 450_00), Posting(CARD_ZET, -450_00))))
    b.receive(d(6), "rahul", 8000_00)
    b.lend_card(d(7), "Abhay used my SBI card", "abhay", 17000_00, CARD_SBI)
    b.split_bill(d(8), "Dinner at Toit", 3000_00, ["rahul", "priya"], DINING)
    b.add(
        Entry(
            d(9),
            "Toit refund",
            (
                Posting(SBI, 300_00),
                Posting(DINING, -100_00),
                Posting(receivable_code("rahul"), -100_00),
                Posting(receivable_code("priya"), -100_00),
            ),
        )
    )
    b.reduce_owed("rahul", 100_00)
    b.reduce_owed("priya", 100_00)
    b.receive(d(10), "priya", 7000_00)
    b.add(
        Entry(
            d(10),
            "INDmoney add money",
            (Posting(STOCKS, 9990_00), Posting("Expenses:Fees:Platform", 10_00), Posting(SBI, -10000_00)),
        )
    )
    b.receive(d(12), "abhay", 16000_00)
    b.add(
        Entry(
            d(12),
            "INR to USD",
            (
                Posting(US, 9947_50, currency="USD", foreign_amount_minor=115_00, fx_rate_micro=86_500_000),
                Posting("Expenses:Fees:FXConversion", 52_50),
                Posting(SBI, -10000_00),
            ),
        )
    )
    b.add(Entry(d(14), "IPO allotted", (Posting(STOCKS, 15000_00), Posting(SBI, -15000_00))))
    b.add(Entry(d(15), "ZET bill", (Posting(CARD_ZET, 450_00), Posting(SBI, -450_00))))
    b.add(Entry(d(16), "Cashback for Abhay", (Posting(CARD_SBI, 1000_00), Posting(receivable_code("abhay"), -1000_00))))
    b.reduce_owed("abhay", 1000_00)
    b.receive(d(18), "rahul", 900_00)
    b.receive(d(18), "priya", 900_00)
    b.add(
        Entry(
            d(20),
            "Sold IPO shares",
            (Posting(SBI, 18000_00), Posting(STOCKS, -15000_00), Posting("Income:CapitalGains:ShortTerm", -3000_00)),
        )
    )
    b.add(
        Entry(
            d(31),
            "USD revaluation",
            (Posting(US, 115_00, memo="revaluation"), Posting("Income:FXGain", -115_00)),
            "system",
        )
    )

    # Every entry balanced, obligations agree with the ledger, nobody owes anything.
    b.check_consistent()
    assert b.owed_by("rahul") == b.owed_by("priya") == b.owed_by("abhay") == 0

    # Money places
    assert b.shown(SBI) == 139650_00
    assert b.shown(STOCKS) == 9990_00
    assert b.shown(US) == 10062_50
    assert b.shown(CARD_SBI) == 16000_00 and b.shown(CARD_ZET) == 0

    # My real spending: only my own shares, fees and conversion cost
    spend = {
        RENT: 7000_00,
        COOK: 1000_00,
        DELIVERY: 450_00,
        DINING: 900_00,
        "Expenses:Fees:Platform": 10_00,
        "Expenses:Fees:FXConversion": 52_50,
    }
    assert {k: b.shown(k) for k in spend} == spend
    total_spend = sum(spend.values())
    total_income = b.shown("Income:Salary") + b.shown("Income:CapitalGains:ShortTerm") + b.shown("Income:FXGain")
    assert (total_spend, total_income) == (9412_50, 103115_00)

    # Net worth = opening + income - spending (the books close)
    net_worth = b.shown(SBI) + b.shown(STOCKS) + b.shown(US) - b.shown(CARD_SBI) - b.shown(CARD_ZET)
    assert net_worth == 50000_00 + total_income - total_spend == 143702_50
