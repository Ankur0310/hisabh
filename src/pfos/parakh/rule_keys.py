"""The taxonomy key for every built-in rule (pfos.tagging.builtin_rules) and outcome name.

Kept beside the layers so a reader sees, in one place, which key each fixed rule answers with. A test fails if
a rule is added without a key here.
"""

RULE_KEYS: dict[str, str] = {
    # investments
    "IPO application": "invest.stocks",
    "INDmoney mutual fund SIP": "invest.mutual_fund",
    "INDmoney stocks": "invest.stocks",
    "CoinDCX (neokred)": "invest.crypto",
    "INDmoney withdrawal": "invest.withdrawal",
    "Mutual fund redemption": "invest.withdrawal",
    "Stock sale / IPO refund": "invest.withdrawal",
    "Investment platform": "invest.stocks",
    # own money moving
    "SBM card bill payment": "transfer.card_bill",
    "SBI Card bill payment": "transfer.card_bill",
    "Card bill payment (any bank)": "transfer.card_bill",
    "Card bill payment received": "transfer.card_bill",
    "Own account (your name in narration)": "transfer.own_account",
    "Own account (your name, shortened)": "transfer.own_account",
    # income
    "Savings interest": "income.interest",
    "NCD / FD interest": "income.interest",
    "Dividend (NACH/ACH)": "income.dividend",
    "Company dividend": "income.dividend",
    "Cashback": "income.cashback",
    "Card cashback": "income.cashback",
    "Google Pay reward": "income.cashback",
    "Salary (NEFT from a company)": "income.salary",
    "Income tax refund": "income.tax_refund",
    # fees and charges
    "Bank charges": "fee.bank_charges",
    "ATM charges": "fee.atm",
    "Bounce charges": "fee.bounce",
    "GST on charges": "fee.gst",
    "Card interest": "fee.interest",
    "Card surcharge": "fee.surcharge",
    "Card fees": "fee.card_annual",
    # card EMIs
    "EMI interest (excluded by owner rule)": "loan.card_emi",
    "EMI instalment / conversion": "loan.card_emi",
    # merchants and kinds of shop
    "Merchant refund (groceries)": "groceries.quick_commerce",
    "Merchant refund (food)": "food.delivery",
    "Merchant refund (travel)": "travel.other",
    "Merchant refund (shopping)": "shopping.online",
    "Food delivery": "food.delivery",
    "Quick commerce": "groceries.quick_commerce",
    "Mobile & internet": "bills.mobile",
    "Cabs": "transport.cab",
    "Online shopping": "shopping.online",
    "Fuel": "transport.fuel",
    "Travel": "travel.other",
    "Public transport": "transport.metro_bus",
    "Subscriptions": "bills.ott",
    "Entertainment": "fun.other",
    "Cafés": "food.cafe",
    "Restaurants": "food.restaurant",
    "Clothing": "shopping.clothing",
    "Electronics": "shopping.electronics",
    "Health & fitness": "health.other",
    "Electricity": "bills.electricity",
    "Education": "education.other",
    "Personal care": "personal.other",
    "Rent": "housing.rent",
    # what is left for the owner (L8), parked meanwhile
    "Small spends (UPI under limit)": "other.small_spends",
    "UPI payment (default)": "other.upi_unknown",
    "Card purchase (default)": "other.other",
}
