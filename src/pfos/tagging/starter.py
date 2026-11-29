"""What the local AI knows before the owner has taught it anything.

A new install has no past decisions to show the AI, so on its own it would start from nothing. These
worked examples, written the way Indian bank, card and UPI statements print lines, show it how common
merchants and kinds of money are usually sorted into the app's default categories. They are shown to
the AI next to the owner's own decisions, as "common examples": the owner's decisions are listed first
and win when the two disagree. Examples whose category the owner has renamed or hidden are left out.

The built-in rules (tagging.builtin_rules) still run first and sort the obvious lines without the AI.
"""

from __future__ import annotations

# (statement text, direction, rupees, type, category full name or None)
EXAMPLES: list[tuple[str, str, int, str, str | None]] = [
    # food
    ("UPI/DR/612300000001/SWIGGY/ICIC/swiggy.stores@icici/Pay", "out", 486, "expense", "Food & Dining › Food Delivery"),
    ("UPI/DR/612300000002/ZOMATO LTD/HDFC/zomato-order@ptybl", "out", 612, "expense", "Food & Dining › Food Delivery"),
    ("POS 4521XXXX1234 BARBEQUE NATION BLR", "out", 2850, "expense", "Food & Dining › Restaurants"),
    ("UPI/DR/612300000003/HALDIRAMS/YESB/haldirams@ybl", "out", 740, "expense", "Food & Dining › Restaurants"),
    (
        "UPI/DR/612300000004/STARBUCKS COFFEE/HDFC/tataStarbucks@hdfcbank",
        "out",
        395,
        "expense",
        "Food & Dining › Cafés & Snacks",
    ),
    ("UPI/DR/612300000005/CHAAYOS/ICIC/chaayos@icici", "out", 260, "expense", "Food & Dining › Cafés & Snacks"),
    ("UPI/DR/612300000006/THIRD WAVE COFFEE/YESB/twc@ybl", "out", 310, "expense", "Food & Dining › Cafés & Snacks"),
    # groceries
    ("UPI/DR/612300000007/BLINKIT/YESB/blinkit.payu@hdfcbank", "out", 864, "expense", "Groceries & Quick Commerce"),
    ("UPI/DR/612300000008/ZEPTO MARKETPLACE/ICIC/zeptonow@ybl", "out", 529, "expense", "Groceries & Quick Commerce"),
    ("UPI/DR/612300000009/SWIGGY INSTAMART/ICIC/instamart@icici", "out", 1120, "expense", "Groceries & Quick Commerce"),
    ("POS 4521XXXX1234 DMART AVENUE SUPERMARTS", "out", 2310, "expense", "Groceries & Quick Commerce"),
    ("UPI/DR/612300000010/BIGBASKET/ICIC/bigbasket@icici", "out", 1675, "expense", "Groceries & Quick Commerce"),
    (
        "UPI/DR/612300000011/RATNADEEP SUPERMARKET/SBIN/ratnadeep@sbi",
        "out",
        940,
        "expense",
        "Groceries & Quick Commerce",
    ),
    # shopping
    ("AMAZON PAY INDIA PRIVATE LIMITED MUMBAI", "out", 1499, "expense", "Shopping › Online Shopping"),
    (
        "UPI/DR/612300000012/FLIPKART INTERNET/AXIS/flipkart@axisbank",
        "out",
        2199,
        "expense",
        "Shopping › Online Shopping",
    ),
    ("UPI/DR/612300000013/MYNTRA DESIGNS/ICIC/myntra@icici", "out", 1849, "expense", "Shopping › Clothing"),
    ("POS 4521XXXX1234 ZUDIO TRENT LTD", "out", 1196, "expense", "Shopping › Clothing"),
    ("POS 4521XXXX1234 WESTSIDE TRENT", "out", 2598, "expense", "Shopping › Clothing"),
    ("POS 4521XXXX1234 CROMA INFINITI RETAIL", "out", 8990, "expense", "Shopping › Electronics"),
    ("RELIANCE DIGITAL RETAIL BANGALORE", "out", 4499, "expense", "Shopping › Electronics"),
    # transport
    ("UPI/DR/612300000014/UBER INDIA/HDFC/uber.payu@hdfcbank", "out", 342, "expense", "Transport › Cabs"),
    ("UPI/DR/612300000015/ANI TECHNOLOGIES OLA/ICIC/olamoney@icici", "out", 286, "expense", "Transport › Cabs"),
    ("UPI/DR/612300000016/RAPIDO/YESB/rapido@ybl", "out", 74, "expense", "Transport › Cabs"),
    ("POS 4521XXXX1234 HPCL PETROL PUMP", "out", 2000, "expense", "Transport › Fuel"),
    ("UPI/DR/612300000017/INDIAN OIL CORP/SBIN/iocl@sbi", "out", 1500, "expense", "Transport › Fuel"),
    ("UPI/DR/612300000018/BMRCL METRO/SBIN/bmrcl@sbi", "out", 500, "expense", "Transport › Public Transport"),
    ("UPI/DR/612300000019/DMRC LTD/HDFC/dmrc@hdfcbank", "out", 300, "expense", "Transport › Public Transport"),
    # bills
    ("BBPS BESCOM ELECTRICITY BILL", "out", 1840, "expense", "Bills & Utilities › Electricity"),
    ("BBPS TATA POWER MUMBAI", "out", 2260, "expense", "Bills & Utilities › Electricity"),
    (
        "UPI/DR/612300000020/AIRTEL PAYMENTS/AIRP/airtelrecharge@airtel",
        "out",
        599,
        "expense",
        "Bills & Utilities › Mobile & Internet",
    ),
    (
        "UPI/DR/612300000021/RELIANCE JIO/ICIC/jiorecharge@icici",
        "out",
        349,
        "expense",
        "Bills & Utilities › Mobile & Internet",
    ),
    ("ACT FIBERNET BBPS", "out", 1180, "expense", "Bills & Utilities › Mobile & Internet"),
    ("NETFLIX.COM MUMBAI", "out", 649, "expense", "Bills & Utilities › Subscriptions"),
    ("SPOTIFY INDIA", "out", 119, "expense", "Bills & Utilities › Subscriptions"),
    ("GOOGLE YOUTUBE PREMIUM", "out", 129, "expense", "Bills & Utilities › Subscriptions"),
    # home, health, care
    ("UPI/DR/612300000022/NOBROKER RENT/YESB/nobroker@yes", "out", 35000, "expense", "Rent & Housing"),
    ("NACH DR SOCIETY MAINTENANCE", "out", 4200, "expense", "Rent & Housing"),
    ("UPI/DR/612300000023/APOLLO PHARMACY/ICIC/apollo@icici", "out", 680, "expense", "Health & Fitness"),
    ("UPI/DR/612300000024/TATA 1MG/YESB/1mg@ybl", "out", 1240, "expense", "Health & Fitness"),
    ("CULTFIT CURE FIT HEALTHCARE", "out", 1999, "expense", "Health & Fitness"),
    ("UPI/DR/612300000025/URBAN COMPANY/ICIC/urbanclap@icici", "out", 899, "expense", "Personal Care"),
    ("UPI/DR/612300000026/NYKAA E RETAIL/HDFC/nykaa@hdfcbank", "out", 1150, "expense", "Personal Care"),
    # going out, travel, learning, giving
    ("UPI/DR/612300000027/BOOKMYSHOW/YESB/bookmyshow@ybl", "out", 620, "expense", "Entertainment"),
    ("PVR INOX LIMITED", "out", 780, "expense", "Entertainment"),
    ("UPI/DR/612300000028/MAKEMYTRIP/ICIC/makemytrip@icici", "out", 6450, "expense", "Travel"),
    ("INDIGO 6E GURGAON", "out", 5230, "expense", "Travel"),
    ("UPI/DR/612300000029/IRCTC/SBIN/irctc@sbi", "out", 1385, "expense", "Travel"),
    ("UPI/DR/612300000030/REDBUS/ICIC/redbus@icici", "out", 950, "expense", "Travel"),
    ("UDEMY ONLINE COURSE", "out", 499, "expense", "Education"),
    ("NEFT DR SCHOOL FEES TERM 2", "out", 42000, "expense", "Education"),
    ("UPI/DR/612300000031/GIVEINDIA/ICIC/giveindia@icici", "out", 1000, "expense", "Gifts & Donations"),
    # fees
    ("SMS CHARGES QTR", "out", 18, "expense", "Fees & Charges › Bank Charges"),
    ("ATM WDL CHARGES", "out", 21, "expense", "Fees & Charges › Bank Charges"),
    ("ANNUAL FEE CARD", "out", 499, "expense", "Fees & Charges › Card Fees & Interest"),
    ("IGST ON FEE", "out", 90, "expense", "Fees & Charges › GST"),
    ("FUEL SURCHARGE", "out", 25, "expense", "Fees & Charges › Surcharges"),
    # money in
    ("NEFT CR-HDFC0000240-ACME SOFTWARE PVT LTD-SALARY NOV", "in", 165000, "income", "Salary"),
    ("INTEREST CREDIT SB A/C", "in", 323, "income", "Interest"),
    ("ACH CR DIVIDEND INFOSYS LTD", "in", 1240, "income", "Dividends"),
    ("CASHBACK CREDIT AMAZON PAY", "in", 75, "income", "Cashback & Rewards"),
    ("AMAZON REFUND ORDER 402", "in", 1499, "refund", "Shopping › Online Shopping"),
    ("UPI/CR/612300000032/SWIGGY REFUND/ICIC/swiggy@icici", "in", 210, "refund", "Food & Dining › Food Delivery"),
    # money moving between my own accounts and investments (no category)
    ("BILLDESK HDFC CREDIT CARD PAYMENT", "out", 15444, "transfer", None),
    ("UPI/DR/612300000033/CRED CLUB/AXIS/cred.club@axisbank/card bill", "out", 19559, "transfer", None),
    ("NACH DR BSE LTD SIP MUTUAL FUND", "out", 5000, "investment", None),
    ("UPI/DR/612300000034/ZERODHA BROKING/HDFC/zerodha@hdfcbank", "out", 10000, "investment", None),
    ("UPI/DR/612300000035/GROWW INVEST/YESB/groww@ybl", "out", 2000, "investment", None),
    ("NEFT CR ZERODHA BROKING PAYOUT", "in", 25000, "investment_withdrawal", None),
]


def examples(category_names: set[str]) -> list[dict]:
    """The examples whose category the owner still has (by its full name), as the AI is shown them."""
    out = []
    for text, direction, rupees, txn_type, category in EXAMPLES:
        if category is not None and category not in category_names:
            continue
        out.append(dict(text=text, dir=direction, amount=rupees, type=txn_type, category=category, common=True))
    return out
