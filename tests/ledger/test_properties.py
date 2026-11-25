"""Property tests: the ledger's rules hold for thousands of random cases, not just hand-picked ones."""

from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from pfos.ledger import (
    Direction,
    Entry,
    Obligation,
    ObligationKind,
    Posting,
    SplitMethod,
    UnbalancedEntryError,
    allocate,
    apply_payment,
    balances,
    reverse_entry,
)

D = date(2026, 12, 1)
ACCOUNTS = [
    "Assets:Bank:SBI",
    "Assets:Cash",
    "Liabilities:Card:ZET",
    "Expenses:Food",
    "Income:Salary",
    "Assets:Receivable:rahul",
]
amount = st.integers(min_value=1, max_value=10**10)


@st.composite
def balanced_entries(draw):
    """Any number of random non-zero lines, closed by one line that makes the sum zero."""
    lines = draw(st.lists(st.tuples(st.sampled_from(ACCOUNTS), amount, st.booleans()), min_size=1, max_size=8))
    postings = [Posting(a, v if positive else -v) for a, v, positive in lines]
    rest = -sum(p.amount_paise for p in postings)
    if rest == 0:
        postings.append(Posting("Assets:Cash", 1))
        postings.append(Posting("Expenses:Food", -1))
    else:
        postings.append(Posting(draw(st.sampled_from(ACCOUNTS)), rest))
    return Entry(D, "random", tuple(postings))


@given(st.lists(balanced_entries(), min_size=1, max_size=20))
def test_total_of_all_balances_is_always_zero(entries):
    assert sum(balances(entries).values()) == 0
    assert (
        balances(entries, rollup=True).get("Assets", 0)
        + balances(entries, rollup=True).get("Liabilities", 0)
        + sum(v for k, v in balances(entries, rollup=True).items() if k in ("Income", "Expenses", "Equity"))
        == 0
    )


@given(balanced_entries(), st.integers(min_value=1, max_value=10**6))
def test_any_change_to_one_line_is_refused(e, delta):
    first, *rest = e.postings
    changed = first.amount_paise + delta
    if changed == 0:
        changed += 1
    try:
        Entry(D, "tampered", (Posting(first.account, changed), *rest))
    except UnbalancedEntryError:
        return
    raise AssertionError("an unbalanced entry was accepted")


@given(balanced_entries())
def test_reversal_cancels_exactly(e):
    b = balances([e, reverse_entry(e, D, "undo")])
    assert all(v == 0 for v in b.values())


@given(amount, st.integers(min_value=1, max_value=12))
def test_equal_split_always_sums_and_is_fair_to_a_paisa(total, n):
    people = [None] + [f"p{i}" for i in range(n - 1)]
    shares = allocate(total, people)
    amounts = [s.amount_paise for s in shares]
    assert sum(amounts) == total
    assert max(amounts) - min(amounts) <= n - 1  # only the payer carries the leftover paise
    assert all(a >= total // n for a in amounts)


@given(amount, st.lists(st.integers(min_value=0, max_value=10_000), min_size=1, max_size=6))
def test_percent_split_always_sums(total, raw):
    if sum(raw) == 0:
        raw = [10_000] + [0] * (len(raw) - 1)
    bp = [r * 10_000 // sum(raw) for r in raw]
    bp[0] += 10_000 - sum(bp)
    people = [None] + [f"p{i}" for i in range(len(bp) - 1)]
    assert sum(s.amount_paise for s in allocate(total, people, SplitMethod.PERCENT, bp)) == total


@given(st.lists(amount, min_size=1, max_size=6), amount)
def test_payments_never_overclear_and_never_lose_money(debts, payment):
    obs = [Obligation(i, "rahul", Direction.THEY_OWE_ME, ObligationKind.SPLIT, d, D) for i, d in enumerate(debts)]
    r = apply_payment(obs, "rahul", payment, Direction.THEY_OWE_ME)
    applied = sum(a.amount_paise for a in r.allocations)
    assert applied + r.overpayment_paise == payment
    assert all(0 <= o.outstanding_paise <= o.amount_paise for o in obs)
    assert r.overpayment_paise == max(0, payment - sum(debts))
