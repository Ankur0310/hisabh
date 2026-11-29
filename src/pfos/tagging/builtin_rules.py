"""Built-in tagging rules from the owner's real statements (V0 BR Appendix B).

Learned rules and the local AI arrive in M4. Until then, anything these rules don't recognise is either
'UPI Payment' (small UPI payments out, as the PRD defines) or 'Not yet classified' (counted in balances only).
"""

import re
from dataclasses import dataclass


@dataclass
class Rule:
    name: str
    pattern: str
    txn_type: str
    category: str | None = None  # category name (expense/income types)
    direction: str | None = None  # only match in / out
    confidence: float = 0.95

    def __post_init__(self):
        self.rx = re.compile(self.pattern, re.I)


# Order matters: first match wins.
RULES = [
    # investments & platforms
    Rule("IPO application", r"^I/DR/", "investment", direction="out"),
    Rule("INDmoney mutual fund SIP", r"indmoneymf", "investment", direction="out"),
    Rule("INDmoney stocks", r"indstocks|INDmoney|INDSTOCK", "investment", direction="out"),
    Rule("CoinDCX (neokred)", r"neokred", "investment", direction="out"),
    Rule("INDmoney withdrawal", r"INDSTOCKS|INDMONEY|INDSTOCK", "investment_withdrawal", direction="in"),
    Rule("Mutual fund redemption", r"MUTUAL FUND", "investment_withdrawal", direction="in"),
    # credit card bill payments (bank side)
    Rule("SBM card bill payment", r"SBM\s*Bank|sbmbank", "transfer", direction="out"),
    Rule(
        "SBI Card bill payment", r"SBI\s*CARD|SBICARD|CARDS\s*PAYMENT|CRED\s*CLUB|CREDCLUB", "transfer", direction="out"
    ),
    # income
    Rule("Savings interest", r"INTEREST CREDIT|INT\.?\s*PD|MONTHLY INTEREST|^INT\b|SB INT", "income", "Interest", "in"),
    Rule(
        "Dividend (NACH/ACH)",
        r"^NACH|ACHCr|ACH CR|CEMTEX|DIVIDEND|\bDIV\b|INT DIV|FINAL DIV",
        "income",
        "Dividends",
        "in",
    ),
    Rule("Cashback", r"CASHBACK", "income", "Cashback & Rewards", "in"),
    # D62: money in that the AI couldn't place
    # D81: salary by NEFT from a company comes before merchant refunds ("NEFT*…*ZEPTO LIMITED" is a salary, not a refund)
    Rule(
        "Salary (NEFT from a company)", r"^NEFT\b.*\b(LIMITED|LTD|PRIVATE|PVT|SALARY)\b", "income", "Salary", "in", 0.85
    ),
    Rule(
        "Merchant refund (groceries)",
        r"BLINKIT|ZEPTO|BIGBASKET|INSTAMART",
        "refund",
        "Groceries & Quick Commerce",
        "in",
        0.9,
    ),
    Rule("Merchant refund (food)", r"ZOMATO|SWIGGY", "refund", "Food Delivery", "in", 0.9),
    Rule(
        "Merchant refund (travel)",
        r"IRCTC|INDIGO|MAKEMYTRIP|MAKE MY|CLEARTRIP|REDBUS|IXIGO|GOIBIBO",
        "refund",
        "Travel",
        "in",
        0.9,
    ),
    Rule(
        "Merchant refund (shopping)",
        r"FLIPKART|AMAZON(?!\s?PRIME)|MYNTRA|AJIO|MEESHO|NYKAA",
        "refund",
        "Online Shopping",
        "in",
        0.9,
    ),
    Rule("Income tax refund", r"ITDTAX|INCOME TAX REFUND|TAX REFUND", "income", "Other Income", "in"),
    Rule(
        "Stock sale / IPO refund",
        r"INDIAN CLEARING|NSE CLEARING|\bICCL\b|ZERODHA|GROWW|UPSTOX",
        "investment_withdrawal",
        direction="in",
    ),
    Rule("NCD / FD interest", r"MUTHOOT|BAJAJ FINANCE|SHRIRAM FIN", "income", "Interest", "in", 0.85),
    Rule("Google Pay reward", r"GOOGLE\s?PAY|googlepay@", "income", "Cashback & Rewards", "in", 0.85),
    Rule("Company dividend", r"^(?:[A-Z]{4}0\d{8,}|\d{11})\s?[A-Z][A-Z ]{6,}", "income", "Dividends", "in", 0.85),
    # fees
    Rule(
        "Bank charges",
        r"^CHRG|SMS ALERT|CHARGES|^CGST|^SGST|^IGST|\bGST\b|ANNUAL FEE|DEBIT CARD FEE",
        "fee",
        "Bank Charges",
        "out",
    ),
    # common merchants
    Rule("Food delivery", r"SWIGGY|ZOMATO", "expense", "Food Delivery", "out", 0.9),
    Rule(
        "Quick commerce",
        r"ZEPTO|BLINKIT|BIGBASKET|INSTAMART|DUNZO|JIOMART",
        "expense",
        "Groceries & Quick Commerce",
        "out",
        0.9,
    ),
    Rule(
        "Mobile & internet", r"AIRTEL|\bJIO\b|VODAFONE|BSNL|ACT FIBERNET", "expense", "Mobile & Internet", "out", 0.85
    ),
    Rule("Cabs", r"\bUBER\b|\bOLA\b|RAPIDO", "expense", "Cabs", "out", 0.85),
    Rule(
        "Online shopping",
        r"AMAZON(?!\s?PRIME)|FLIPKART|MYNTRA|MEESHO|AJIO|NYKAA",
        "expense",
        "Online Shopping",
        "out",
        0.85,
    ),
    Rule("Fuel", r"PETROL|\bFUEL\b|HPCL|BPCL|INDIAN OIL|IOCL|SHELL", "expense", "Fuel", "out", 0.85),
    # D62: well-known Indian merchants (the AI kept filing these as 'UPI Payment')
    Rule(
        "Investment platform",
        r"WINT\s?WEALTH|GROWW|ZERODHA|UPSTOX|KUVERA|SMALLCASE|ANGEL\s?ONE|ABANS|"
        r"INDIAN CLEARING|NSE CLEARING|\bICCL\b|GOLDEN\s?PI|GRIP INVEST|JIRAAF",
        "investment",
        direction="out",
    ),
    Rule(
        "Travel",
        r"GOINDIGO|\bINDIGO\b|MAKEMYTRIP|MAKE MY|CLEARTRIP|REDBUS|IRCTC|IXIGO|YATRA|EASEMYTRIP|GOIBIBO|"
        r"AIR\s?INDIA|SPICEJET|AKASA|AGODA|BOOKING\.COM|\bOYO\b|AIRBNB|TRAVELOG|ABHIBUS|THOMAS COOK|"
        r"ZOOMCAR|TREEBO|FABHOTEL",
        "expense",
        "Travel",
        "out",
        0.9,
    ),
    Rule(
        "Public transport",
        r"METRO RAIL|\bDMRC\b|BMRCL|NAMMA METRO|MUMBAI METRO|\bBMTC\b|\bBEST\b BUS|"
        r"FASTAG|\bNETC\b",
        "expense",
        "Public Transport",
        "out",
        0.85,
    ),
    Rule(
        "Subscriptions",
        r"NETFLIX|SPOTIFY|HOTSTAR|PRIME\s?VIDEO|YOUTUBE|APPLE\.COM|APPLE MEDIA|GOOGLE PLAY|"
        r"SONYLIV|\bZEE5\b|JIOCINEMA|OPENAI|CHATGPT|ANTHROPIC|CLAUDE\.AI|MICROSOFT|ADOBE|LINKEDIN",
        "expense",
        "Subscriptions",
        "out",
        0.85,
    ),
    Rule(
        "Entertainment",
        r"BOOKMYSHOW|BOOK MY SHOW|\bPVR\b|\bINOX\b|CINEPOLIS|PLAY\s?ARENA|SMAAAASH|TIMEZONE|"
        r"DISTRICT APP|PAYTM INSIDER",
        "expense",
        "Entertainment",
        "out",
        0.85,
    ),
    Rule(
        "Cafés",
        r"STARBUCKS|CHAAYOS|THIRD WAVE|BLUE TOKAI|\bCCD\b|CAFE COFFEE DAY|CHAI POINT|TEA VILLA",
        "expense",
        "Cafés & Snacks",
        "out",
        0.85,
    ),
    Rule(
        "Restaurants",
        r"DOMINO|MCDONALD|\bKFC\b|BURGER KING|PIZZA HUT|SUBWAY|HALDIRAM|BEHROUZ|FAASOS|EATSURE|"
        r"BARBEQUE|BIRYANI|RESTAURANT|DHABA|\bEATS?\b",
        "expense",
        "Restaurants",
        "out",
        0.85,
    ),
    Rule(
        "Clothing",
        r"\bTRENDS\b|ZUDIO|WESTSIDE|PANTALOONS|LIFESTYLE|MAX FASHION|\bH&M\b|UNIQLO|DECATHLON|"
        r"MENS WEA|GARMENT|FASHION|TAILOR|\bBATA\b|\bPUMA\b|ADIDAS|\bNIKE\b",
        "expense",
        "Clothing",
        "out",
        0.85,
    ),
    Rule(
        "Electronics",
        r"CROMA|RELIANCE DIGITAL|VIJAY SALES|APPLE STORE|SAMSUNG|ONEPLUS|\bMI STORE",
        "expense",
        "Electronics",
        "out",
        0.85,
    ),
    Rule(
        "Health & fitness",
        r"APOLLO|PHARMEASY|\b1MG\b|TATA 1MG|NETMEDS|MEDPLUS|PHARMACY|CHEMIST|HOSPITAL|CLINIC|"
        r"DIAGNOSTIC|PATHOLOG|CULT\.?FIT|CULTFIT|\bGYM\b|FITNESS|PRACTO",
        "expense",
        "Health & Fitness",
        "out",
        0.85,
    ),
    Rule(
        "Electricity",
        r"BESCOM|ELECTRICITY|TATA POWER|ADANI ELEC|MSEDCL|TORRENT POWER|\bBSES\b|UPPCL|KESCO|"
        r"TNEB|TSSPDCL|APSPDCL|WBSEDCL",
        "expense",
        "Electricity",
        "out",
        0.85,
    ),
    Rule(
        "Education",
        r"UDEMY|COURSERA|UNACADEMY|BYJU|UPGRAD|SCALER|\bSCHOOL\b|COLLEGE|UNIVERSITY|EDUCATION",
        "expense",
        "Education",
        "out",
        0.85,
    ),
    Rule(
        "Personal care",
        r"URBAN\s?COMPANY|URBANCLAP|SALON|PARLOU?R|BARBER|\bSPA\b",
        "expense",
        "Personal Care",
        "out",
        0.85,
    ),
    Rule("Rent", r"NOBROKER|\bRENT\b", "expense", "Rent & Housing", "out", 0.8),
]


# Credit card statements only (account kind = credit_card)
CARD_RULES = [
    Rule(
        "Card bill payment received",
        r"Bill Payment|PAYMENT RECEIVED|PAYMENT - THANK|AUTOPAY|PAYMENT RCVD",
        "transfer",
        direction="in",
    ),
    Rule("Card cashback", r"CASHBACK", "income", "Cashback & Rewards", "in"),
    Rule(
        "EMI interest (excluded by owner rule)",
        r"EMI.*INT|INTEREST.*EMI|EMI PROCESSING|FLEXIPAY.*INT",
        "emi_adjustment",
    ),
    Rule(
        "EMI instalment / conversion",
        r"\bEMI\b(?!s\))|INSTAL+MENT|FLEXIPAY|ENCASH|EMI CONVERSION|PRINCIPAL",
        "emi_adjustment",
    ),
    Rule("Card interest", r"INTEREST|FINANCE CHARGES", "fee", "Card Fees & Interest", "out"),
    Rule("Card surcharge", r"SURCHARGE", "fee", "Surcharges", "out"),
    Rule(
        "Card fees",
        r"ANNUAL FEE|LATE (PAYMENT )?FEE|OVERLIMIT|CARD FEE|\bGST\b|IGST|CGST|SGST",
        "fee",
        "Card Fees & Interest",
        "out",
    ),
]


@dataclass
class Classification:
    txn_type: str
    category: str | None
    review_status: str  # auto_ok / needs_review
    confidence: float
    rule: str


def owner_aliases(owner_name: str) -> list:
    """'Asha Verma' -> ['ASHAVERMA', 'ASHA VERMA']; single names are too risky to match alone."""
    n = " ".join(owner_name.upper().split())
    if " " not in n:
        return []
    return [n, n.replace(" ", "")]


def is_owner_payee(payee: str, aliases=()) -> bool:
    """D52: 'ASHA VERMA', 'ASHAVERMA', and bank-shortened 'ASHA VE' / 'ASHA V' all match; 'ASHA' alone doesn't."""
    full = next((a for a in aliases if " " in a), "")
    if not full or not payee:
        return False
    p = " ".join(payee.upper().split())
    first, last = full.split(" ", 1)[0], full.split(" ")[-1]
    if p.replace(" ", "") == full.replace(" ", ""):
        return True
    if p.startswith(first + " "):
        rest = p[len(first) + 1 :].replace(" ", "")
        return 1 <= len(rest) and last.startswith(rest)
    return False


CAME_BACK = re.compile(r"REFUND|REVERS|RVSL|RETURN", re.I)


def _known_merchant(text: str, direction: str) -> Classification | None:
    """The common merchant list (tagging.merchant_list), after the rules above and before the UPI defaults."""
    from pfos.tagging.merchants import find

    m = find(text)
    if not m:
        return None
    why = f"Known merchant: {m.name}"
    if direction == "out":
        return Classification(m.txn_type, m.category, "auto_ok", 0.85, why)
    if m.txn_type == "investment":
        return Classification("investment_withdrawal", None, "auto_ok", 0.85, why)
    if m.txn_type == "expense" and CAME_BACK.search(text):
        return Classification("refund", m.category, "auto_ok", 0.85, why)
    return None


SMALL = "Small daily spends"
SMALL_RULE = "Small spends (UPI under limit)"


def small_limit() -> int:
    """Paise. 0 = off. Owner setting on the Train page (default ₹500)."""
    try:
        from pfos import settings_store

        return int(float(settings_store.get("small_spend_limit", "500") or 0) * 100)
    except Exception:  # noqa: BLE001 — no DB in pure parser tests
        return 0


def classify(
    narration: str, direction: str, amount_paise: int, aliases=(), account_kind: str = "bank"
) -> Classification:
    text = narration or ""
    up = text.upper()
    if account_kind == "credit_card":
        for r in CARD_RULES:
            if r.direction and r.direction != direction:
                continue
            if r.rx.search(text):
                return Classification(r.txn_type, r.category, "auto_ok", r.confidence, r.name)
        if direction == "in" and re.search(r"REFUND|REVERSAL|REVERSED", up):
            return Classification("unclassified", None, "needs_review", 0.0, "Card refund (choose category)")
    for a in aliases:
        if a and a in up and re.search(r"IMPS|NEFT|UPI|RTGS|TRANSFER|TRF", up):
            return Classification("transfer", None, "auto_ok", 0.9, "Own account (your name in narration)")
    for r in RULES:
        if r.direction and r.direction != direction:
            continue
        if r.rx.search(text):
            return Classification(r.txn_type, r.category, "auto_ok", r.confidence, r.name)
    known = _known_merchant(text, direction)
    if known:
        return known
    is_upi = up.startswith("UPI") or "/UPI" in up
    if is_upi and aliases:
        from pfos.tagging.counterparty import extract

        if is_owner_payee(extract(text).name, aliases):
            return Classification("transfer", None, "auto_ok", 0.85, "Own account (your name, shortened)")
    if account_kind == "credit_card" and direction == "out" and not is_upi:
        return Classification("expense", "Miscellaneous", "needs_review", 0.3, "Card purchase (default)")
    if direction == "out" and is_upi and 0 < amount_paise < small_limit():
        # D74: small UPI / QR payments (chai, auto, sabzi) — one owner setting instead of a thousand cards
        return Classification("expense", SMALL, "auto_ok", 0.9, SMALL_RULE)
    if direction == "out" and is_upi:
        # PRD: UPI payments default to 'UPI Payment'. ≥ ₹3,000 may be lending → review (BR-L7).
        status = "needs_review" if amount_paise >= 3_000_00 else "auto_ok"
        return Classification("expense", "UPI Payment", status, 0.5, "UPI payment (default)")
    return Classification("unclassified", None, "needs_review", 0.0, "No rule matched")
