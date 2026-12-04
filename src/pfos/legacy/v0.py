"""Convert V0 data (accounts, categories, transactions) into ledger entries.

Input is the V0 database, which was checked row by row against the original statements.
Rules:
- Every V0 account becomes a ledger account (banks/cash/FD/investments = assets, cards = liabilities);
  its typed opening balance becomes an entry against Equity:Opening.
- Every V0 row read from a statement becomes a statement line, and its posting points to that line.
- Posting sign is the same for every account: money in is +, money out is - (debit-positive).
- The other side of each row comes from its type and category. A transfer pair (same transfer
  group, amounts cancel) becomes ONE entry. Rows the app made to stand in for a missing statement
  side (card/US/IPO/bond mirrors) become EXPECTED postings.
- Money whose other side is in no account yet (e.g. an unpaired investment) goes to a clearing
  account and is counted, so it can be matched later rather than hidden.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from pfos.db.ledger_tables import EntryRow, LedgerAccountRow, PostingRow, StatementLineRow
from pfos.db.models import Account, Category, ImportFile, Setting, Transaction
from pfos.domain.calculations import account_balance
from pfos.domain.types import LIABILITY_KINDS
from pfos.ledger import fx
from pfos.ledger.accounts import payable_code, receivable_code
from pfos.ledger.journal import Entry, Posting, PostingStatus
from pfos.match import funding, shares, waiting
from pfos.people import service as people
from pfos.services import fx as fx_rates
from pfos.services import loans
from pfos.store import ledger as store
from pfos.tagging.builtin_rules import is_owner_payee, owner_aliases
from pfos.tagging.counterparty import extract

MIRRORS = {"card_mirror", "us_mirror", "ipo_mirror", "bond_mirror"}  # stand-ins for a statement not yet seen
SYSTEM = {"booked_gain", "us_value", "reconcile"}  # values the app computes, not money movements
CLEARING = funding.CLEARING
FAILED = "Equity:Failed payments"
UNCLASSIFIED = funding.UNCLASSIFIED
CARD_ISSUER_OF_PARSER = {"sbm_zet_card": "SBM", "sbm_novio_card": "SBM", "sbi_card": "SBI Card"}


def _seg(name: str) -> str:
    """A readable account-code segment: no colons, single spaces."""
    return re.sub(r"\s+", " ", name.replace(":", "-")).strip() or "Unnamed"


def account_code(a: Account) -> str:
    kind = a.kind
    if kind == "credit_card":
        return f"Liabilities:Card:{_seg(a.name)}"
    if kind == "bank":
        return f"Assets:Bank:{_seg(a.name)}"
    if kind == "cash":
        return f"Assets:Cash:{_seg(a.name)}"
    if kind == "fd":
        return f"Assets:FD:{_seg(a.name)}"
    if kind == "loan":
        return f"Liabilities:Loan:{_seg(a.name)}"
    return f"Assets:Invest:{_seg(a.name)}"  # investment, crypto


def category_code(c: Category, by_id: dict[int, Category]) -> str:
    parts = [_seg(c.name)]
    seen = {c.id}
    p = c.parent_id
    while p is not None and p in by_id and p not in seen:
        seen.add(p)
        parts.insert(0, _seg(by_id[p].name))
        p = by_id[p].parent_id
    root = "Income" if c.kind == "income" else "Expenses"
    return ":".join([root, *parts])


def person_key(t: Transaction) -> str:
    key = (t.counterparty_key or "").strip()
    return _seg(key) if key else "unknown"


@dataclass
class Report:
    entries: int = 0
    statement_lines: int = 0
    transfer_pairs: int = 0
    expected_postings: int = 0
    clearing_rows: int = 0  # rows whose other side is still unknown after routing
    by_type: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    by_route: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    people: dict[str, int] = field(default_factory=dict)
    obligations: dict[str, int] = field(default_factory=dict)
    share_answers_replayed: int = 0
    waiting_answers_replayed: int = 0
    loan_payments_split: int = 0
    category_check: tuple[int, int] = (0, 0)  # (cells, matching V0), measured before share answers are applied


def counter_account(t: Transaction, cat_codes: dict[int, str]) -> str:
    """The account on the other side of a single V0 row."""
    tt = t.txn_type
    if tt in ("income", "expense", "fee", "refund"):
        if t.category_id and t.category_id in cat_codes:
            return cat_codes[t.category_id]
        return "Income:Uncategorised" if tt == "income" else "Expenses:Uncategorised"
    if tt in ("lent", "lent_repayment"):
        return receivable_code(person_key(t))
    if tt in ("borrowed", "borrowed_repayment"):
        return payable_code(person_key(t))
    if tt == "emi_adjustment":
        return "Equity:Adjustments:EMI"
    if tt == "unclassified":
        return UNCLASSIFIED
    if tt == "failed":  # left and came back: both lines meet here and cancel out
        return FAILED
    return CLEARING  # transfer / investment / investment_withdrawal with no matching other side


def history(s: Session) -> funding.History:
    """Where the imported bank and card statements start."""
    starts: dict[str, date] = {}
    q = (
        select(Account.source_parser, Account.kind, func.min(ImportFile.period_from))
        .join(ImportFile, ImportFile.account_id == Account.id)
        .where(ImportFile.status == "committed", ImportFile.period_from.is_not(None))
        .group_by(Account.source_parser, Account.kind)
    )
    first_bank: date | None = None
    for parser, kind, first in s.execute(q).tuples():
        if first is None:
            continue
        if kind == "bank":
            first_bank = first if first_bank is None else min(first_bank, first)
        issuer = CARD_ISSUER_OF_PARSER.get(parser or "")
        if issuer:
            starts[issuer] = first if issuer not in starts else min(starts[issuer], first)
    return funding.History(first_bank, starts)


def _owner_check(s: Session):
    name = s.get(Setting, "owner_full_name")
    aliases = owner_aliases(name.value) if name and name.value else []
    return lambda payee: bool(aliases) and is_owner_payee(payee, aliases)


Money = tuple[str, int]  # (currency, rupees per unit x 1,000,000)
INR: Money = ("INR", fx.MICRO)


def _account_money(a: Account) -> Money:
    """An account's currency and the owner's rate for it (1 for rupees; 1 when no rate is set yet)."""
    cur = getattr(a, "currency", "INR") or "INR"
    if cur == "INR":
        return INR
    return cur, fx_rates.rate_micro(cur) or fx.MICRO


def _money_posting(
    code: str,
    minor: int,
    money: Money,
    status: PostingStatus = PostingStatus.CONFIRMED,
    statement_line_id: int | None = None,
    memo: str = "",
) -> Posting:
    cur, rate = money
    if cur == "INR":
        return Posting(code, minor, status, statement_line_id, memo=memo)
    return Posting(code, fx.to_inr(minor, rate), status, statement_line_id, cur, minor, rate, memo=memo)


def _posting(code: str, t: Transaction, line_id: int | None, money: Money = INR) -> Posting:
    amount = t.amount_paise if t.direction == "in" else -t.amount_paise
    status = PostingStatus.EXPECTED if t.tag_source in MIRRORS else PostingStatus.CONFIRMED
    return _money_posting(code, amount, money, status=status, statement_line_id=line_id, memo=f"v0:{t.id}")


def convert(s: Session) -> Report:
    """Build the ledger from V0 tables in this database. The ledger must be empty."""
    if s.scalar(select(func.count()).select_from(EntryRow)):
        raise RuntimeError("The ledger already has entries; convert a fresh copy of the database")
    store.seed_standard_chart(s)
    rep = Report()

    accounts = {a.id: a for a in s.scalars(select(Account))}
    cats = {c.id: c for c in s.scalars(select(Category))}
    codes: dict[int, str] = {}
    for a in accounts.values():
        codes[a.id] = account_code(a)
        row = store.ensure_account(s, codes[a.id], a.name, legacy_account_id=a.id)
        if row.legacy_account_id is None:
            row.legacy_account_id = a.id
    cat_codes: dict[int, str] = {}
    for c in sorted(cats.values(), key=lambda c: c.id):
        code = category_code(c, cats)
        row = store.ensure_account(s, code, c.name, legacy_category_id=c.id)
        if row.legacy_category_id is None:  # a standard account with the same name (e.g. Income:Salary)
            row.legacy_category_id = c.id
        elif row.legacy_category_id != c.id:  # two V0 categories with the same name: keep them apart
            code = f"{code} #{c.id}"
            store.ensure_account(s, code, c.name, legacy_category_id=c.id)
        cat_codes[c.id] = code

    # Opening balances (V0 stores cards as amount owed, so flip to debit-positive).
    money = {a.id: _account_money(a) for a in accounts.values()}
    for a in accounts.values():
        if a.opening_balance_paise:
            raw = -a.opening_balance_paise if a.kind in LIABILITY_KINDS else a.opening_balance_paise
            main_p = _money_posting(codes[a.id], raw, money[a.id])
            store.save_entry(
                s,
                Entry(
                    a.opening_date or date(1970, 1, 1),
                    f"Opening balance: {a.name}",
                    (main_p, Posting("Equity:Opening", -main_p.amount_paise)),
                    source="system",
                ),
            )
            rep.entries += 1

    hist = history(s)
    is_owner = _owner_check(s)
    loan_refs = loans.index(s)
    rep.people = people.sync(s)
    txns = list(s.scalars(select(Transaction).order_by(Transaction.date, Transaction.id)))
    line_of: dict[int, int] = {}
    for t in txns:
        if t.import_id is None and not (t.fingerprint or "").startswith("sms:"):
            continue  # a line you added by hand; a bank SMS is a statement line until its statement arrives
        acct_row = store.get_account(s, codes[t.account_id])
        assert acct_row is not None
        line = StatementLineRow(
            import_file_id=t.import_id,
            ledger_account_id=acct_row.id,
            date=t.date,
            amount_paise=t.amount_paise,
            direction=t.direction,
            raw_text=t.raw_narration or "",
            fingerprint=t.fingerprint or f"v0:{t.id}",
            legacy_transaction_id=t.id,
        )
        s.add(line)
        s.flush()
        line_of[t.id] = line.id
        rep.statement_lines += 1

    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.transfer_group_id:
            groups[t.transfer_group_id].append(t)

    done: set[int] = set()
    for t in txns:
        if t.id in done:
            continue
        rep.by_type[t.txn_type] += 1
        pair = groups.get(t.transfer_group_id or "", [])
        if len(pair) == 2 and all(x.id not in done for x in pair):
            p1, p2 = (_posting(codes[x.account_id], x, line_of.get(x.id), money[x.account_id]) for x in pair)
            if p1.amount_paise + p2.amount_paise == 0 and pair[0].account_id != pair[1].account_id:
                e = Entry(min(x.date for x in pair), (pair[0].raw_narration or "Transfer")[:200], (p1, p2), "statement")
                store.save_entry(s, e)
                done.update(x.id for x in pair)
                rep.entries += 1
                rep.transfer_pairs += 1
                rep.expected_postings += sum(p.status is PostingStatus.EXPECTED for p in (p1, p2))
                continue
        main = _posting(codes[t.account_id], t, line_of.get(t.id), money[t.account_id])
        other = counter_account(t, cat_codes)
        memo = f"v0:{t.id} {t.txn_type}"
        loan_code = loans.match(t, accounts[t.account_id].kind, loan_refs)
        if loan_code:  # an EMI or payment towards one of my loans (its number is in the text)
            other, memo = loan_code, f"{memo} | loan payment"
            rep.by_route["loan payment"] += 1
        elif t.txn_type in people.LENDING and (
            who := people.resolve(s, t.counterparty_key or "", extract(t.raw_narration or "").vpa)
        ):
            other = people.person_account(s, who, owes_me=t.txn_type in ("lent", "lent_repayment"))
        if other in (CLEARING, UNCLASSIFIED) and (ruled := waiting.rule_for(s, t.counterparty_key or "", t.direction)):
            if ruled.startswith(waiting.TRANSFER):  # joined with the other account's line after all rows are in
                other = waiting.IN_TRANSIT_PREFIX + ruled.rsplit(":", 1)[-1]
                memo = f"{memo} | your rule {ruled}"
            else:
                other, memo = ruled, f"{memo} | your rule"
            rep.by_route["your rule"] += 1
        elif other in (CLEARING, UNCLASSIFIED):
            a = accounts[t.account_id]
            r = funding.route(
                funding.Line(
                    t.date,
                    a.kind,
                    a.source_parser or "",
                    t.txn_type,
                    t.direction,
                    t.raw_narration or "",
                    t.counterparty_name or "",
                ),
                hist,
                is_owner,
            )
            other, memo = r.account, f"{memo} | {r.reason.value}"
            rep.by_route[r.reason.value] += 1
            if other in (CLEARING, UNCLASSIFIED):
                rep.clearing_rows += 1
        e = Entry(
            t.date,
            (t.raw_narration or t.description or t.txn_type)[:200],
            (main, Posting(other, -main.amount_paise, memo=memo)),
            "system" if (t.tag_source in SYSTEM or t.tag_source in MIRRORS) else "statement",
        )
        store.save_entry(s, e)
        done.add(t.id)
        rep.entries += 1
        rep.expected_postings += main.status is PostingStatus.EXPECTED

    # Remembered "transfer to my account X" answers: join each with X's own line where it exists.
    pending = (
        s.execute(
            select(PostingRow.entry_id, PostingRow.memo).where(
                PostingRow.memo.like(f"%| your rule {waiting.TRANSFER}%")
            )
        )
        .tuples()
        .all()
    )
    for entry_id, memo in pending:
        waiting.transfer(s, entry_id, memo.split(f"your rule {waiting.TRANSFER}", 1)[1].strip())
    rep.waiting_answers_replayed = waiting.replay(s)
    rep.category_check = category_parity(s)
    rep.share_answers_replayed = shares.replay(s)
    rep.loan_payments_split = loans.split_payments(s)
    rep.obligations = people.rebuild_obligations(s)
    return rep


@dataclass(frozen=True)
class Parity:
    account: str
    v0_paise: int
    ledger_paise: int

    @property
    def ok(self) -> bool:
        return self.v0_paise == self.ledger_paise


def parity(s: Session) -> list[Parity]:
    """V0 balance vs ledger balance for every V0 account, both as V0 shows them."""
    txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
    bal = store.account_balances(s)
    foreign = dict(
        s.execute(
            select(LedgerAccountRow.code, func.sum(PostingRow.foreign_amount_minor))
            .join(PostingRow, PostingRow.account_id == LedgerAccountRow.id)
            .where(PostingRow.currency != "INR")
            .group_by(LedgerAccountRow.code)
        )
        .tuples()
        .all()
    )
    out = []
    for a in s.scalars(select(Account).where(Account.kind != "loan")):  # a loan has no statements to match
        raw = bal.get(account_code(a), 0) if (a.currency or "INR") == "INR" else int(foreign.get(account_code(a)) or 0)
        shown = -raw if a.kind in LIABILITY_KINDS else raw
        out.append(Parity(a.name, account_balance(a, txns), shown))
    return out


def legacy_rows_converted(s: Session) -> tuple[int, int]:
    """(V0 rows, V0 rows that appear in exactly one posting)."""
    total = s.scalar(select(func.count()).select_from(Transaction)) or 0
    memos = [m for (m,) in s.execute(select(PostingRow.memo)).all() if m.startswith("v0:")]
    ids: dict[str, int] = defaultdict(int)
    for m in memos:
        if " " not in m:  # the main posting of a row carries just "v0:<id>"
            ids[m] += 1
    return total, sum(1 for v in ids.values() if v == 1)


def category_parity(s: Session) -> tuple[int, int]:
    """(category x month cells, cells where V0 and the ledger agree) for income, expense, fee, refund."""
    v0: dict[tuple[int, str], int] = defaultdict(int)
    money = {a.id: _account_money(a) for a in s.scalars(select(Account))}
    for t in s.scalars(select(Transaction).where(Transaction.txn_type.in_(("income", "expense", "fee", "refund")))):
        if t.category_id is not None:
            cur, rate = money.get(t.account_id, INR)
            amt = t.amount_paise if cur == "INR" else fx.to_inr(t.amount_paise, rate)
            v0[(t.category_id, t.date.strftime("%Y-%m"))] += -amt if t.txn_type == "refund" else amt
    led: dict[tuple[int, str], int] = defaultdict(int)
    q = (
        select(
            LedgerAccountRow.legacy_category_id,
            LedgerAccountRow.type,
            EntryRow.date,
            PostingRow.amount_paise,
            PostingRow.memo,
        )
        .join(PostingRow, PostingRow.account_id == LedgerAccountRow.id)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .where(LedgerAccountRow.legacy_category_id.is_not(None))
    )
    for cat, typ, day, amt, memo in s.execute(q).tuples():
        assert cat is not None
        if "your rule" in memo or "answered" in memo or "loan" in memo:
            continue  # routed by the owner or to a loan (V0 had no category for these rows, or a different one)
        led[(cat, day.strftime("%Y-%m"))] += amt if typ == "expense" else -amt
    keys = set(v0) | set(led)
    return len(keys), sum(1 for k in keys if v0[k] == led[k])
