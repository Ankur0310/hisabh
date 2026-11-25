"""A tiny in-memory 'book' used by the scenario tests.

It strings the ledger rules together the way the app will: shared bills create obligations,
money from a person clears them oldest first, and every step is a balanced Entry.
(Phase 2 turns this into the real Split-and-settle use case; the scenarios stay as its spec.)
"""

from __future__ import annotations

from datetime import date

from pfos.ledger import (
    Direction,
    Entry,
    Obligation,
    ObligationKind,
    Posting,
    SplitMethod,
    allocate,
    apply_payment,
    balances,
    split_bill_entry,
)
from pfos.ledger.accounts import payable_code, receivable_code
from pfos.ledger.journal import natural_balance
from pfos.ledger.obligations import PaymentResult, settlement_entry

THEY = Direction.THEY_OWE_ME
SBI = "Assets:Bank:SBI"


class Book:
    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.obligations: list[Obligation] = []

    # -- writing -------------------------------------------------------------
    def add(self, e: Entry) -> Entry:
        self.entries.append(e)
        return e

    def _owe(self, person: str, paise: int, day: date, kind: ObligationKind) -> None:
        self.obligations.append(Obligation(len(self.obligations) + 1, person, THEY, kind, paise, day))

    def split_bill(
        self,
        day: date,
        description: str,
        total: int,
        friends: list[str],
        expense: str,
        paid_from: str = SBI,
        method: SplitMethod = SplitMethod.EQUAL,
        values: list[int] | None = None,
    ) -> Entry:
        shares = allocate(total, [None, *friends], method, values)
        for s in shares:
            if s.person is not None and s.amount_paise:
                self._owe(s.person, s.amount_paise, day, ObligationKind.SPLIT)
        return self.add(split_bill_entry(day, description, paid_from, expense, shares))

    def lend_card(self, day: date, description: str, person: str, paise: int, card: str) -> Entry:
        """A friend spends on my card: card due goes up, the friend owes me, none of it is my spend."""
        self._owe(person, paise, day, ObligationKind.LOAN)
        return self.add(
            Entry(day, description, (Posting(receivable_code(person), paise), Posting(card, -paise)), "manual")
        )

    def receive(self, day: date, person: str, paise: int, into: str = SBI) -> PaymentResult:
        """Money from a person: clears what they owe (oldest first); any extra becomes money I owe back."""
        r = apply_payment(self.obligations, person, paise, THEY)
        applied = paise - r.overpayment_paise
        if applied:
            self.add(settlement_entry(day, person, applied, into, THEY))
        if r.overpayment_paise:
            self.add(
                Entry(
                    day,
                    f"{person} overpaid",
                    (Posting(into, r.overpayment_paise), Posting(payable_code(person), -r.overpayment_paise)),
                    "settlement",
                )
            )
        return r

    def reduce_owed(self, person: str, paise: int) -> None:
        """Lower what a person owes without money changing hands (a refund share, an agreed cashback)."""
        r = apply_payment(self.obligations, person, paise, THEY)
        assert r.overpayment_paise == 0, "reduced by more than the person owed"

    # -- reading -------------------------------------------------------------
    def raw(self, account: str) -> int:
        return balances(self.entries).get(account, 0)

    def shown(self, account: str) -> int:
        """What a person expects to see: money in the bank, amount owed on a card, income earned."""
        return natural_balance(account, self.raw(account))

    def owed_by(self, person: str) -> int:
        """From the obligations list. Must always equal the person's receivable account."""
        return sum(o.outstanding_paise for o in self.obligations if o.person == person)

    def check_consistent(self) -> None:
        people = {o.person for o in self.obligations}
        for p in people:
            assert self.owed_by(p) == self.raw(receivable_code(p)), f"{p}: obligations and ledger disagree"
        assert sum(balances(self.entries).values()) == 0
