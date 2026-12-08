"""Read one bank SMS: how much, money out or in, which account (last digits), who, which reference, which day.

Banks change their wording often, so this looks for what every payment SMS has (an amount, a debit or credit
word, the account's last digits) instead of one template per bank. Anything that is not a completed payment is
ignored: OTPs, offers, due-date and autopay reminders, money requests, failed or declined payments, balances.
Capture (pfos.sms.capture) then keeps a payment only if its digits match one of your accounts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

# Not a payment that happened: say nothing about it.
NOT_A_PAYMENT = re.compile(
    r"\b(otp|one[- ]time password|verification code|passcode)\b"
    r"|\bwill be (debited|deducted|charged|credited|refunded|reversed)\b|\bis due\b|\bdue (on|by|date)\b|\bminimum (amount )?due\b"
    r"|\b(has )?requested\b|\bcollect request\b|\bpayment request\b"
    r"|\b(scheduled|upcoming|reminder)\b"
    r"|\bpre-?approved\b|\bapply now\b|\boffer\b|\bcashback of upto\b|\beligible for\b",
    re.I,
)

# a failed payment says nothing, unless the SMS is the money coming back for it
FAILED = re.compile(r"\b(failed|declined|unsuccessful|could not be|not processed|rejected)\b", re.I)
GIVEN_BACK = re.compile(r"\b(reversed|refunded|refund of|credited back)\b", re.I)

_AMT = r"(?:rs\.?|inr|₹)\s*(\d[\d,]*(?:\.\d{1,2})?)"  # starts with a digit: "Rs.," is not an amount
AMOUNT = re.compile(_AMT, re.I)
# SBI and others: "debited by 250.0" with no currency
VERB_AMOUNT = re.compile(
    r"\b(?:debited|credited)\s+(?:by|for|with)\s+(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d{1,2})?)", re.I
)
BALANCE_BEFORE = re.compile(
    r"(avl\.?|avail(able)?|bal(ance)?|limit|outstanding)\W*(bal(ance)?|lmt|limit)?\W*(is|:)?\W*$", re.I
)

OUT_WORDS = re.compile(
    r"\b(debited|debit|spent|sent|paid|withdrawn|withdrawal|purchase|transferred|deducted|used for)\b"
    r"|^txn\b|\bdr\.",
    re.I,
)
IN_WORDS = re.compile(r"\b(credited|received|deposited|refund(ed)?|reversed|reversal)\b", re.I)

DIGITS = re.compile(
    r"(?:[xX*]+\s?|ending\s+(?:with|in)?\s*|a/?c\s*(?:no\.?)?\s*[xX*]*|acct\s*[xX*]*|card\s*(?:no\.?)?\s*[xX*]*)(\d{3,5})\b",
    re.I,
)
CARD = re.compile(r"\b(credit card|debit card|card)\b", re.I)
VPA = re.compile(r"\b([a-z0-9][\w.\-]{1,}@[a-z]{2,})\b", re.I)
REF = re.compile(
    r"(?:\bref(?:erence)?\s*(?:no\.?|number)?|\brefno|\bupi\s*(?:ref\s*(?:no\.?)?)?|\brrn|\btxn\s*(?:id|no\.?)?|\butr)"
    r"[\s:.#-]*(\d{9,16})\b",
    re.I,
)
UPI_PATH = re.compile(r"\bUPI/(?:P2[MA]|DR|CR)/(\d{9,16})/([^/\n]+)", re.I)

_STOP = (
    r"(?=\s+(?:on|at|ref|refno|upi|avl|bal|not\s+you|dated|via|using|txn|info|from|for|is|has|with)\b|[.;,\n(]|\s*$)"
)
PAYEE_PATTERNS = (
    re.compile(r";\s*([A-Za-z][\w .&'-]{1,40}?)\s+credited\b", re.I),  # "...debited; SHOP credited"
    re.compile(r"\btrf to\s+([A-Za-z][\w .&'-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\btransfer from\s+([A-Za-z][\w .&'-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\bto\s+(?:vpa\s+)?([A-Za-z][\w .&'@-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\bat\s+([A-Za-z0-9][\w .&'*-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\bon\s+\S*\d\S*\s+on\s+([A-Za-z][\w .&'*-]{1,40}?)" + _STOP, re.I),  # "on 01-Dec-26 on SHOP"
    re.compile(r"\bfrom\s+(?:vpa\s+)?([A-Za-z][\w .&'@-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\bby\s+(?:vpa\s+)?([A-Za-z][\w .&'@-]{1,40}?)" + _STOP, re.I),
    re.compile(r"\btowards\s+([A-Za-z][\w .&'-]{1,40}?)" + _STOP, re.I),
)
NOT_A_PAYEE = re.compile(
    r"^(your|you|a/?c|ac|acct|account|card|bank|the|beneficiary|mobile|upi|self|rs|inr|\w+ bank)\b", re.I
)

MONTHS = {m: i for i, m in enumerate(("jan feb mar apr may jun jul aug sep oct nov dec").split(), 1)}
DATES = (
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b"), "dmy"),
    (re.compile(r"\b(\d{1,2})[- ]?([A-Za-z]{3})[A-Za-z]*[- ]?(\d{2,4})\b"), "dMy"),
)


@dataclass(frozen=True)
class SmsPayment:
    amount_paise: int
    direction: str  # out / in, for the account the SMS is about
    last4: str  # the account's or card's last digits ("" if the SMS gives none)
    card: bool
    payee: str
    vpa: str
    reference: str
    on: date
    balance_paise: int | None = None


def _paise(text: str) -> int:
    return round(float(text.replace(",", "")) * 100)


def _amount(body: str) -> tuple[int | None, int | None]:
    """The payment's amount, and the balance if the SMS gives one."""
    amount = balance = None
    for m in AMOUNT.finditer(body):
        before = body[max(0, m.start() - 30) : m.start()]
        if BALANCE_BEFORE.search(before):
            balance = balance if balance is not None else _paise(m.group(1))
        elif amount is None:
            amount = _paise(m.group(1))
    if amount is None:
        verb = VERB_AMOUNT.search(body)
        if verb:
            amount = _paise(verb.group(1))
    return amount, balance


def _direction(body: str) -> str | None:
    o, i = OUT_WORDS.search(body), IN_WORDS.search(body)
    if o and i:
        return "out" if o.start() < i.start() else "in"
    return "out" if o else ("in" if i else None)


def _date(body: str, received: datetime) -> date:
    got = received.date()
    for rx, kind in DATES:
        for m in rx.finditer(body):
            try:
                if kind == "ymd":
                    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                elif kind == "dmy":
                    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                else:
                    mon = MONTHS.get(m.group(2)[:3].lower())
                    if mon is None:
                        continue
                    d, mo, y = int(m.group(1)), mon, int(m.group(3))
                if y < 100:
                    y += 2000
                on = date(y, mo, d)
            except ValueError:
                continue
            if got - timedelta(days=31) <= on <= got + timedelta(days=1):  # a real date near the SMS, not a ref
                return on
    return got


def _payee(body: str, direction: str) -> tuple[str, str]:
    vpa_m = VPA.search(body)
    vpa = vpa_m.group(1).lower() if vpa_m else ""
    m = UPI_PATH.search(body)
    if m:
        return m.group(2).strip(), vpa
    for rx in PAYEE_PATTERNS:
        if direction == "in" and rx.pattern.startswith(r"\bto\s"):
            continue  # "credited to your A/c": the account, not the payer
        if direction == "out" and rx.pattern.startswith((r"\bfrom\s", r"\bby\s")):
            continue  # "debited from A/c": the account, not the payee
        for found in rx.finditer(body):
            name = found.group(1).strip(" .-")
            if name and not NOT_A_PAYEE.match(name) and not name.replace(" ", "").isdigit():
                if "@" in name:
                    return (name.split("@")[0], name.lower())
                if vpa and vpa.startswith(name.lower()):  # the name was a VPA cut at a dot: the whole handle
                    return vpa.split("@")[0], vpa
                return name, vpa
    if vpa:
        return vpa.split("@")[0], vpa
    return "", vpa


def parse(sender: str, body: str, received: datetime) -> SmsPayment | None:
    """The payment in a bank SMS, or None if it is not a completed payment."""
    text = re.sub(r"[ \t]+", " ", (body or "").strip())
    if not text or NOT_A_PAYMENT.search(text):
        return None
    if FAILED.search(text) and not GIVEN_BACK.search(text):
        return None
    amount, balance = _amount(text)
    direction = _direction(text)
    if not amount or not direction:
        return None
    digits = DIGITS.search(text)
    payee, vpa = _payee(text, direction)
    ref = REF.search(text) or UPI_PATH.search(text)
    return SmsPayment(
        amount_paise=amount,
        direction=direction,
        last4=digits.group(1)[-4:] if digits else "",
        card=bool(CARD.search(text)),
        payee=re.sub(r"\s+", " ", payee)[:60],
        vpa=vpa,
        reference=ref.group(1) if ref else "",
        on=_date(text, received),
        balance_paise=balance,
    )
