"""Who is on the other side of a transaction, from the statement text (D41).

key  = stable identity used by learned rules ("never ask again"): letters/digits of the payee name, upper case.
kind = person / business / unknown (used for the ₹3,000 rule and to help the AI).
"""

import re
from dataclasses import dataclass

# D-layer: shops and people use the same UPI apps (@ybl, @paytm, @okicici…), so the app after the @ says
# little. The part before the @ decides: "paytmqr…", "q12345…", "blinkit" are shops; "ramesh44" is a person.
MERCHANT_VPA = re.compile(
    r"paytm|bharatpe|vyapar|razorpay|\brzp\b|\.rzp|payu|merchant|^q\d{5,}|cashfree|billdesk|"
    r"phonepe\.|pinelabs|juspay|easebuzz|\.ybl|ybl\.|\.stores?\b",
    re.I,
)
# handles banks give to businesses collecting money (not the personal "ok…" handles)
MERCHANT_HANDLES = {"hdfcbank", "icici", "axisbank", "yesbank", "yesbankltd", "kotak", "fbpe", "pthdfc"}
HANDLE = re.compile(r"([A-Za-z0-9.\-_]{2,})@([A-Za-z]{2,})")


def _shop_handle(vpa: str) -> bool:
    from pfos.tagging.merchants import handle_merchant

    m = HANDLE.search(vpa or "")
    local, app = (m.group(1), m.group(2).lower()) if m else ((vpa or "").strip(), "")
    if not local:
        return False
    local = local.split("-")[-1]
    return bool(MERCHANT_VPA.search(local) or app in MERCHANT_HANDLES or handle_merchant(local))


BUSINESS_WORDS = re.compile(
    r"\b(LTD|LIMITED|PVT|PRIVATE|STORE|STORES|SHOP|MART|ENTERPRISES?|TECH|TECHNOLOG|FOODS?|CAFE|"
    r"RESTAURANT|HOTEL|PHARMA|MEDICAL|SERVICES|SOLUTIONS|TRADERS|AGENCY|INDUSTRIES|BAZAAR|"
    r"PETROL|FUELS?|MARKET|MARKETPLACE|ONLINE|PAY|INDIA|INTERNET|CLUB|MUTUAL|FUND|BANK|CARD|"
    r"PHARMACY|CHEMISTS?|MEDICOS?|DRUGS?|KIRANA|GENERAL|DAIRY|BAKERY|SWEETS|TEA|CHAI|STALL|TRADING|CENTRE|CENTER|"
    # words in Indian shop names that are almost never part of a person's name ("GAME PAL" is a games shop)
    r"GAMES?|GAMING|ZONE|HUB|STUDIOS?|ACADEMY|CLASSES|COACHING|INSTITUTE|SCHOOL|COLLEGE|TUITIONS?|"
    r"TRAVELS?|TOURS|HOLIDAYS|MOTORS|AUTOMOBILES?|GARAGE|AUTOMOTIVE|ELECTRONICS|ELECTRICALS?|MOBILES?|"
    r"COMMUNICATIONS?|TELECOM|FASHIONS?|COLLECTIONS?|GARMENTS?|TEXTILES?|BOUTIQUE|FOOTWEAR|SHOES|TAILORS?|"
    r"OPTICALS?|OPTICIANS?|JEWELLERS?|JEWELLERY|JEWELERS?|SALON|PARLOU?R|SPA|GYM|FITNESS|CLINIC|HOSPITALS?|"
    r"NURSING|DENTAL|DIAGNOSTICS?|PATHOLOGY|LABS?|HARDWARE|PAINTS|FURNITURE|FURNISHINGS?|BOOKS?|BOOKSTORE|"
    r"STATIONERY|STATIONERS|PRINTERS|PRINTING|XEROX|PHOTOSTAT|LAUNDRY|DRY ?CLEANERS?|CATERERS?|DHABA|"
    r"BHOJANALAYA|BIRYANI|PIZZA|BURGERS?|JUICE|BAKERS|CONFECTIONERY|KITCHEN|MESS|CANTEEN|TIFFINS?|PETS|"
    r"VETERINARY|FLORISTS?|FLOWERS|GIFTS|TOYS|SPORTS|CYCLES|TYRES|AGENCIES|DISTRIBUTORS?|WHOLESALE|RETAIL|"
    r"EXPORTS|IMPORTS|CONSTRUCTIONS?|BUILDERS|REALTY|PROPERTIES|INFRA|LOGISTICS|COURIERS?|CARGO|TRANSPORTS?|"
    r"CABS|TAXI|EMPORIUM|BHANDAR|KENDRA|PALACE|SUPERMARKET|HYPERMARKET|PROVISIONS?|VEGETABLES|FRUITS|"
    r"CHICKEN|MUTTON|MEAT|FISH|EGGS|MILK)\b",
    re.I,
)
KNOWN_MERCHANTS = re.compile(
    # a brand starts a word ("UBER" must not match inside "HUBERT", "OLA" inside "BHOLA"); the shortest ones
    # must also end it
    r"(?:"
    r"SWIGGY|ZOMATO|ZEPTO|BLINKIT|AMAZON|FLIPKART|MYNTRA|RAPIDO|AIRTEL|NETFLIX|"
    r"SPOTIFY|INDMONEY|INDSTOCK|NEOKRED|DMART|BIGBASKET|INSTAMART|SNABBIT|CTRLX|BLUSMART|"
    r"INDIGO|MAKE\s?MY|CLEARTRIP|REDBUS|IRCTC|IXIGO|YATRA|GOIBIBO|TRAVELOG|AGODA|AIRBNB|"
    r"TRENDS|ZUDIO|WESTSIDE|DECATHLON|CROMA|APOLLO|PHARMEASY|NETMEDS|BOOKMYSHOW|"
    r"STARBUCKS|CHAAYOS|DOMINO|MCDONALD|WINT\s?WEALTH|GROWW|ZERODHA|UPSTOX|ABANS|"
    r"NATIONAL|AVENUE|NIAMY|PLAY\s?ARENA|URBAN\s?COMPANY|NOBROKER"
    r"|(?<![A-Za-z])(?:UBER|OLA|JIO|KFC|PVR|INOX|CULT)(?![A-Za-z]))",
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


# notes that say nothing about what was bought (apps fill them in, or they are cut to nothing)
_EMPTY_NOTES = re.compile(
    r"^(UPI|PAY|PAYMENT|PAID|SENT|SEND|COLLECT|REQUEST|NA|NIL|NO ?REMARKS?|TRANSFER|IMPS|OK|OR|SE|PA)\b", re.I
)


def upi_note(narration: str) -> str:
    """The note typed when paying, as some banks print it last: 'UPI/DR/62646/NIAMY IN/UTIB/niamyinter/Book'
    -> 'Book'. Cut short by the bank ('Book' may be 'Booking'); '' when there is none or it says nothing."""
    parts = (narration or "").strip().split("/")
    if len(parts) > 6 and parts[0].upper() == "UPI" and parts[1].upper() in ("DR", "CR", "DRC"):
        note = " ".join("/".join(parts[6:]).split())
        if len(note) >= 3 and not _EMPTY_NOTES.match(note) and not note.isdigit():
            return note[:40]
    return ""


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
    from pfos.tagging.merchants import find_hit

    handle = vpa or next((m.group(0) for m in HANDLE.finditer(n)), "")  # for deciding only; vpa stays as read
    # a known merchant's name on a personal handle (a phone number, @ok...) is more likely a person's name:
    # "TANISHQ SHARMA" paying from 98xxxxxxxx@okaxis is not the jeweller
    personal = bool(re.fullmatch(r"\d{10}", vpa or "")) or "@ok" in handle.lower()
    hit = find_hit(n)
    known = hit is not None and (hit.by == "handle" or not personal)
    if KNOWN_MERCHANTS.search(name) or BUSINESS_WORDS.search(name) or _shop_handle(handle) or known:
        kind = "business"
    elif u.startswith(("UPI", "IMPS")) and (
        re.fullmatch(r"\d{10}", vpa or "") or "@ok" in handle.lower() or len(name.split()) in (1, 2, 3)
    ):
        kind = "person"
    else:
        kind = "unknown"
    return Counterparty(key=key, name=name.title() if name.isupper() else name, kind=kind, vpa=vpa)
