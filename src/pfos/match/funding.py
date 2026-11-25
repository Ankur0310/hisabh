"""Where does money go when only one side of it is on a statement?

A bank top-up to INDmoney and the shares it later buys are two separate statement lines, and one
top-up often pays for several buys, so they cannot be paired one to one. Each platform gets a
wallet account instead: top-ups go in, buys come out, sales and withdrawals reverse that. What is
left in a wallet is money sitting on the platform, or a gap worth explaining.

Lines from before the other statement's history starts (old card bills, mutual fund buys before the
first bank statement) go to an Equity history account: real money, outside the imported period.
Anything still unexplained stays in clearing with a reason, so it can be asked about, never hidden.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

WALLET = "Assets:Invest:Wallet"
OWN_UNTRACKED = "Assets:OtherAccounts"  # the owner's own accounts that are not in the app
BEFORE_BANK = "Equity:History:BeforeBankStatements"
BEFORE_CARD = "Equity:History:BeforeCardStatements"
CLEARING = "Assets:Clearing:Unmatched"
UNCLASSIFIED = "Assets:Clearing:Unclassified"

PLATFORM_OF_PARSER: dict[str, str] = {
    "indmoney_equity": "INDmoney",
    "indmoney_mf": "INDmoney",
    "indmoney_us": "INDmoneyUS",
    "coindcx": "CoinDCX",
    "bonds_manual": "Bonds",
}

# Bank statement text -> platform. Order matters: the first match wins.
BANK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"FINZOOME|INDMONEY GLOBAL"), "INDmoneyUS"),
    (re.compile(r"INDMONEY|INDSTOCK"), "INDmoney"),
    (re.compile(r"INDIAN ?CLEARING|BSE ?CLEARING|NSE ?CLEARING|MUTUAL|\bCAMS\b|KFIN"), "INDmoney"),
    (re.compile(r"COINDCX|NEBLIO"), "CoinDCX"),
    (re.compile(r"WINT ?WEALTH|ABANS|GRIP ?INVEST|GOLDEN ?PI|JIRAAF"), "Bonds"),
]
CARD_ISSUERS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"SBM ?BANK|SBMBANK"), "SBM"),
    (re.compile(r"SBI ?CARD|SBICARD"), "SBI Card"),
]


class Reason(str, Enum):
    WALLET = "platform wallet"
    BEFORE_BANK = "before bank statements start"
    BEFORE_CARD = "card bill from before card statements start"
    OWN_ACCOUNT = "own account not in the app"
    CARD_UNMATCHED = "card payment with no line on the card statement"
    PLATFORM_UNKNOWN = "investment, platform not recognised"
    TRANSFER_UNKNOWN = "transfer, other account not recognised"
    UNCLASSIFIED = "not yet classified"


@dataclass(frozen=True)
class Line:
    """One statement line whose other side is not known yet."""

    date: date
    account_kind: str  # bank, credit_card, investment, crypto, cash, fd
    source_parser: str
    txn_type: str  # transfer, investment, investment_withdrawal, unclassified
    direction: str  # in | out
    text: str  # statement narration
    payee: str = ""  # payee name read from the narration, used to spot the owner's own accounts


@dataclass(frozen=True)
class History:
    """Where the imported statements start, so older money is recognised as history, not error."""

    first_bank_date: date | None
    first_card_date: dict[str, date] = field(default_factory=dict)  # issuer -> first card statement date


@dataclass(frozen=True)
class Route:
    account: str
    reason: Reason


def platform_from_text(text: str) -> str | None:
    t = text.upper()
    for pattern, platform in BANK_PATTERNS:
        if pattern.search(t):
            return platform
    return None


def card_issuer(text: str) -> str | None:
    t = text.upper()
    for pattern, issuer in CARD_ISSUERS:
        if pattern.search(t):
            return issuer
    return None


def route(line: Line, history: History, is_owner: Callable[[str], bool] = lambda _t: False) -> Route:
    """Decide the account for the unknown side of a line."""
    if line.txn_type == "unclassified":
        return Route(UNCLASSIFIED, Reason.UNCLASSIFIED)

    # Platform side: buys and sales inside a platform report draw on that platform's wallet.
    if line.account_kind in ("investment", "crypto"):
        platform = PLATFORM_OF_PARSER.get(line.source_parser)
        if platform is None:
            return Route(CLEARING, Reason.PLATFORM_UNKNOWN)
        if history.first_bank_date and line.date < history.first_bank_date:
            return Route(BEFORE_BANK, Reason.BEFORE_BANK)
        return Route(f"{WALLET}:{platform}", Reason.WALLET)

    # Bank side.
    if line.txn_type in ("investment", "investment_withdrawal"):
        platform = platform_from_text(line.text)
        if platform:
            return Route(f"{WALLET}:{platform}", Reason.WALLET)
        return Route(CLEARING, Reason.PLATFORM_UNKNOWN)

    if line.txn_type == "transfer":
        issuer = card_issuer(line.text)
        if issuer:
            first = history.first_card_date.get(issuer)
            if first is None or line.date < first:
                return Route(BEFORE_CARD, Reason.BEFORE_CARD)
            return Route(CLEARING, Reason.CARD_UNMATCHED)
        if is_owner(line.payee):
            return Route(OWN_UNTRACKED, Reason.OWN_ACCOUNT)
        return Route(CLEARING, Reason.TRANSFER_UNKNOWN)

    return Route(CLEARING, Reason.TRANSFER_UNKNOWN)
