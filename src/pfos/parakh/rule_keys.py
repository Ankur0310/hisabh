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

# key of every merchant in pfos.tagging.merchant_list (moves into merchants/*.json in M2)
MERCHANT_KEYS: dict[str, str] = {
    "1mg": "health.pharmacy", "5Paisa": "invest.stocks", "Adani Gas": "bills.gas", "Airtel": "bills.mobile",
    "Ajio": "shopping.online", "Amazon": "shopping.online", "Amazon Prime": "bills.ott",
    "Angel One": "invest.stocks", "Apollo": "health.pharmacy", "BESCOM": "bills.electricity",
    "BigBasket": "groceries.quick_commerce", "Blinkit": "groceries.quick_commerce", "BluSmart": "transport.cab",
    "BookMyShow": "fun.movies", "BSNL": "bills.mobile", "CESC": "bills.electricity", "Cleartrip": "travel.other",
    "Cult.fit": "health.fitness", "Dhan": "invest.stocks", "DMart": "groceries.supermarket",
    "Dunzo": "groceries.quick_commerce", "EaseMyTrip": "travel.other", "FirstCry": "shopping.online",
    "Flipkart": "shopping.online", "Goibibo": "travel.other", "Groww": "invest.stocks",
    "HDFC Securities": "invest.stocks", "Hotstar": "bills.ott", "ICICI Direct": "invest.stocks",
    "IGL": "bills.gas", "IRCTC": "travel.trains", "Instamart": "groceries.quick_commerce", "Jio": "bills.mobile",
    "JioCinema": "bills.ott", "JioMart": "groceries.quick_commerce", "Lenskart": "health.eye",
    "Mahanagar Gas": "bills.gas", "MakeMyTrip": "travel.other", "Medplus": "health.pharmacy",
    "Meesho": "shopping.online", "Motilal Oswal": "invest.stocks", "Myntra": "shopping.online",
    "Netflix": "bills.ott", "Netmeds": "health.pharmacy", "Nykaa": "shopping.online", "Ola": "transport.cab",
    "PVR": "fun.movies", "Paytm Money": "invest.stocks", "PharmEasy": "health.pharmacy", "Practo": "health.doctor",
    "Rapido": "transport.cab", "RedBus": "travel.bus", "Shopsy": "shopping.online", "Snapdeal": "shopping.online",
    "Sony LIV": "bills.ott", "Spencer": "groceries.supermarket", "Spotify": "bills.music",
    "Swiggy": "food.delivery", "Tata Cliq": "shopping.online", "Tata Power": "bills.electricity",
    "Uber": "transport.cab", "Upstox": "invest.stocks", "Vi": "bills.mobile", "YouTube Premium": "bills.ott",
    "Zee5": "bills.ott", "Zepto": "groceries.quick_commerce", "Zerodha": "invest.stocks",
    "Zomato": "food.delivery",
}  # fmt: skip
