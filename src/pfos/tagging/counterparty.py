"""Who is on the other side of a transaction, from the statement text (D41).

key  = stable identity used by learned rules ("never ask again"): letters/digits of the payee name, upper case.
kind = person / business / unknown (used for the ₹3,000 rule and to help the AI).
"""

import re
from dataclasses import dataclass

MERCHANT_VPA = re.compile(
    r"paytm|bharatpe|vyapar|razorpay|\brzp\b|\.rzp|payu|merchant|^q\d{5,}|cashfree|billdesk|"
    r"phonepe\.|pinelabs|juspay|easebuzz|hdfcbank|icici|axis|yesbank|ybl\.|\.ybl",
    re.I,
)
BUSINESS_WORDS = re.compile(
    r"\b(LTD|LIMITED|PVT|PRIVATE|STORE|STORES|SHOP|MART|ENTERPRISES?|TECH|TECHNOLOG|FOODS?|CAFE|"
    r"RESTAURANT|HOTEL|PHARMA|MEDICAL|SERVICES|SOLUTIONS|TRADERS|AGENCY|INDUSTRIES|BAZAAR|"
    r"PETROL|FUELS?|MARKET|MARKETPLACE|ONLINE|PAY|INDIA|INTERNET|CLUB|MUTUAL|FUND|BANK|CARD)\b",
    re.I,
)
KNOWN_MERCHANTS = re.compile(
    r"SWIGGY|ZOMATO|ZEPTO|BLINKIT|AMAZON|FLIPKART|MYNTRA|UBER|OLA|RAPIDO|AIRTEL|JIO|NETFLIX|"
    r"SPOTIFY|INDMONEY|INDSTOCK|NEOKRED|DMART|BIGBASKET|INSTAMART|SNABBIT|CTRLX|BLUSMART|"
    r"INDIGO|MAKE\s?MY|CLEARTRIP|REDBUS|IRCTC|IXIGO|YATRA|GOIBIBO|TRAVELOG|AGODA|AIRBNB|"
    r"TRENDS|ZUDIO|WESTSIDE|DECATHLON|CROMA|APOLLO|PHARMEASY|NETMEDS|BOOKMYSHOW|PVR|INOX|"
    r"STARBUCKS|CHAAYOS|DOMINO|MCDONALD|KFC|WINT\s?WEALTH|GROWW|ZERODHA|UPSTOX|ABANS|"
    r"NATIONAL|AVENUE|NIAMY|PLAY\s?ARENA|REDBUS|URBAN\s?COMPANY|NOBROKER|CULT",
    re.I,
)


@dataclass
class Counterparty:
    key: str
    name: str
    kind: str  # person / business / unknown
    vpa: str = ""


def _norm(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", name.upper())


def _clean(name: str) -> str:
    return " ".join(name.replace("*", " ").split()).strip(" /-")


def extract(narration: str) -> Counterparty:
    n = (narration or "").strip()
    u = n.upper()
    name, vpa = "", ""
    parts = n.split("/")
    if u.startswith("UPI/") or u.startswith("SURCHARGE_FEE/UPI/"):
        if u.startswith("SURCHARGE_FEE/"):
            parts = parts[1:]
        if len(parts) > 3 and parts[1].upper() in ("DR", "CR", "DRC"):  # SBI / IDFC / SBM cards
            name = parts[3]
            vpa = parts[5] if len(parts) > 5 else ""
        elif len(parts) > 1:  # Kotak: UPI/<payee>/<bank>/<ref>/
            name = parts[1]
    elif u.startswith("NEFT") or "NEFT*" in u:
        bits = [b for b in re.split(r"\*", n) if b.strip()]
        name = re.sub(r"^\d+\s*", "", bits[-1]) if bits else ""
    elif u.startswith("IMPS/"):
        name = parts[2] if len(parts) > 2 else ""
    elif u.startswith(("NACH", "ACH")):
        name = re.sub(r"^(NACH|ACH)\S*\s*", "", n, flags=re.I)
    elif re.match(r"^(BUY|SELL) ", u):  # investment orders
        m = re.search(r"× (.+?) @", n) or re.search(r"^(?:BUY|SELL) [\d.]+ (\S+)", n)
        name = m.group(1) if m else n
    else:
        words = re.findall(r"[A-Za-z][A-Za-z&.]+", n)
        name = " ".join(words[:3])
    name = _clean(name)
    key = _norm(name)[:40]
    if not key:
        key = _norm(n)[:24]
        name = name or n[:40]
    if KNOWN_MERCHANTS.search(name) or BUSINESS_WORDS.search(name) or (vpa and MERCHANT_VPA.search(vpa)):
        kind = "business"
    elif u.startswith(("UPI", "IMPS")) and (
        re.fullmatch(r"\d{10}", vpa or "") or "@ok" in vpa.lower() or len(name.split()) in (1, 2, 3)
    ):
        kind = "person"
    else:
        kind = "unknown"
    return Counterparty(key=key, name=name.title() if name.isupper() else name, kind=kind, vpa=vpa)
