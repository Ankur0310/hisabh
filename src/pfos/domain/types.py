"""Transaction types and their effect (V0 BR §4). This table is the accounting core."""

from dataclasses import dataclass

ACCOUNT_KINDS = {
    "bank": "Bank account",
    "cash": "Cash",
    "credit_card": "Credit card",
    "fd": "Fixed deposit",
    "investment": "Investment",
    "crypto": "Crypto",
    "loan": "Loan I am repaying",
}
LIABILITY_KINDS = {"credit_card", "loan"}
ASSET_CLASSES = {
    "": "—",
    "in_stocks": "Indian stocks & ETFs",
    "mutual_funds": "Mutual funds",
    "us_stocks": "US stocks",
    "crypto": "Crypto",
    "bonds": "Bonds & market-linked debentures",
}
PAYMENT_METHODS = {
    "upi": "UPI",
    "card": "Card",
    "neft": "NEFT",
    "imps": "IMPS",
    "nach": "NACH/Auto-debit",
    "cash": "Cash",
    "other": "Other",
}


@dataclass(frozen=True)
class TxnType:
    key: str
    label: str
    direction: str  # direction on the main account: in / out / "pair" (two accounts)
    counts_income: bool
    counts_expense: int  # +1 adds to expenses, -1 reduces expenses (refund), 0 none
    category_kind: str  # income / expense / "" (no category)
    manual: bool  # offered in the manual entry form in M1


TXN_TYPES = {
    t.key: t
    for t in [
        TxnType("income", "Income", "in", True, 0, "income", True),
        TxnType("expense", "Expense", "out", False, 1, "expense", True),
        TxnType("fee", "Fee / charge / tax", "out", False, 1, "expense", True),
        TxnType("refund", "Refund", "in", False, -1, "expense", True),
        TxnType("transfer", "Transfer (own accounts)", "pair", False, 0, "", True),
        TxnType("investment", "Investment", "pair", False, 0, "", True),
        TxnType("investment_withdrawal", "Investment withdrawal", "pair", False, 0, "", True),
        TxnType("lent", "Money lent", "out", False, 0, "", False),
        TxnType("lent_repayment", "Repayment received", "in", False, 0, "", False),
        TxnType("borrowed", "Money borrowed", "in", False, 0, "", False),
        TxnType("borrowed_repayment", "Repaid a loan (to a person)", "out", False, 0, "", False),
        TxnType("emi_adjustment", "EMI adjustment", "any", False, 0, "", False),
        TxnType("unclassified", "Not yet classified", "any", False, 0, "", False),
        TxnType("failed", "Failed payment (money came back)", "any", False, 0, "", False),
    ]
}
PAIR_TYPES = {k for k, t in TXN_TYPES.items() if t.direction == "pair"}


def signed_effect(account_kind: str, direction: str, amount_paise: int) -> int:
    """Change to the account's balance.

    Assets: money in increases the balance.
    Credit cards: the 'balance' is the outstanding amount; spending (out) increases it, payments (in) reduce it.
    """
    if account_kind in LIABILITY_KINDS:
        return amount_paise if direction == "out" else -amount_paise
    return amount_paise if direction == "in" else -amount_paise
