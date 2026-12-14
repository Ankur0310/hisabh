"""Link the two sides of a transfer between your own accounts (BR-M1–M4, D49).

Candidates: one-sided rows typed transfer or not-yet-classified, on bank / cash / card accounts (investment
platform sides come from their reports, so they're not paired). A pair = same amount, opposite directions,
different accounts, dates within 2 days.
- Auto-link when there's a clear signal: both already marked transfer, a card-payment marker on the card
  side, or your name on either side.
- Otherwise the pair is suggested on the Transfers page for you to confirm.
Linking changes no balance: both rows already exist; it only makes sure neither counts as income/expense.
"""

import re
import uuid

from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Account, ImportFile, Transaction
from pfos.tagging.builtin_rules import owner_aliases

PAIR_TYPES = {"transfer", "unclassified"}
# CRED the app, as a word: a bare "CRED" also matched CREDIT and CREDITED (a card refund linked to any payment)
CARD_MARKERS = re.compile(r"BILL PAYMENT|PAYMENT RECEIVED|SBM ?BANK|SBI CARD|\bCRED\b")
CAME_BACK = re.compile(r"REFUND|REVERS|RVSL|CASHBACK")  # money back on a card is never a bill payment by itself
UNLINKED = "unlinked"  # tag_source of a row the owner unlinked: never linked or mirrored again without them
OK_KINDS = {"bank", "cash", "credit_card"}


def _signal(a: Transaction, b: Transaction, kinds, aliases) -> bool:
    if a.txn_type == "transfer" and b.txn_type == "transfer":
        return True
    text = f"{a.raw_narration} {b.raw_narration}".upper()
    if any(al in text for al in aliases):
        return True
    card_side = a if kinds[a.account_id] == "credit_card" else b if kinds[b.account_id] == "credit_card" else None
    if card_side is not None and CARD_MARKERS.search(text) and not CAME_BACK.search(card_side.raw_narration.upper()):
        return True
    return False


def find_pairs(s, max_days: int = 2):
    """Returns (sure_pairs, suggested_pairs) as lists of (out_txn, in_txn)."""
    kinds = {a.id: a.kind for a in s.scalars(select(Account))}
    aliases = owner_aliases(settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""))
    rows = [
        t
        for t in s.scalars(
            select(Transaction).where(Transaction.transfer_group_id.is_(None), Transaction.txn_type.in_(PAIR_TYPES))
        )
        if kinds.get(t.account_id) in OK_KINDS and not t.splits
    ]
    outs = [t for t in rows if t.direction == "out"]
    ins = {}
    for t in rows:
        if t.direction == "in":
            ins.setdefault(t.amount_paise, []).append(t)
    cands = []
    for o in outs:
        for i in ins.get(o.amount_paise, []):
            if i.account_id == o.account_id or abs((i.date - o.date).days) > max_days:
                continue
            sure = UNLINKED not in (o.tag_source, i.tag_source) and _signal(o, i, kinds, aliases)
            cands.append((0 if sure else 1, abs((i.date - o.date).days), o, i, sure))
    cands.sort(key=lambda c: (c[0], c[1], c[2].date))
    used, sure_pairs, maybe = set(), [], []
    for _, _, o, i, sure in cands:
        if o.id in used or i.id in used:
            continue
        used.update((o.id, i.id))
        (sure_pairs if sure else maybe).append((o, i))
    return sure_pairs, maybe


def link(o: Transaction, i: Transaction) -> str:
    gid = str(uuid.uuid4())
    for t in (o, i):
        t.transfer_group_id, t.txn_type, t.category_id = gid, "transfer", None
        t.ai_suggestion = ""
        if t.review_status == "needs_review":
            t.review_status = "auto_ok"
        if t.tag_source in (None, "none", "builtin_rule", "ai", UNLINKED):
            t.tag_source = "transfer_match"
    return gid


def auto_link(s) -> dict:
    sure, maybe = find_pairs(s)
    for o, i in sure:
        link(o, i)
    return {"linked": len(sure), "suggested": len(maybe)}


CARD_BILL = re.compile(r"SBM\s*Bank|sbmbank|SBI\s*CARD|SBICARD|CARDS\s*PAYMENT", re.I)
HANDLE = re.compile(r"(sbmbank\d+|sbicard[a-z.]*\w)", re.I)
MIRROR = "card_mirror"


def _family(text: str) -> str:
    return "sbm" if re.search(r"SBM\s*Bank|sbmbank", text or "", re.I) else "sbi_card"


def _card_family(acct: Account) -> str:
    return (
        "sbm"
        if (acct.source_parser or "").startswith("sbm") or "SBM" in (acct.institution or "").upper()
        else "sbi_card"
    )


def sync_card_payments(s) -> int:
    """D63: a card bill paid from your bank AFTER the card's last statement reduces the card now.

    The bank row gets a linked 'payment received' on the card (tag card_mirror). The next card statement
    replaces it with the statement's own payment row. Which card: the one whose last statement due equals the
    amount, else the only card of that issuer, else the card that earlier payments to the same UPI handle
    went to; otherwise it's left for you on the Transfers page."""
    cards = list(s.scalars(select(Account).where(Account.kind == "credit_card", Account.is_archived.is_(False))))
    if not cards:
        return 0
    last = {}
    for c in cards:
        f = s.scalar(
            select(ImportFile)
            .where(ImportFile.account_id == c.id, ImportFile.status == "committed", ImportFile.period_to.is_not(None))
            .order_by(ImportFile.period_to.desc())
        )
        if f:
            last[c.id] = f
    banks = {a.id: a for a in s.scalars(select(Account).where(Account.kind.in_(("bank", "cash"))))}
    handle_to_card = {}
    for t in s.scalars(
        select(Transaction).where(
            Transaction.account_id.in_(list(banks)),
            Transaction.transfer_group_id.is_not(None),
            Transaction.direction == "out",
        )
    ):
        m = HANDLE.search(t.raw_narration or "")
        if not m:
            continue
        other = s.scalar(
            select(Transaction).where(Transaction.transfer_group_id == t.transfer_group_id, Transaction.id != t.id)
        )
        if other and other.account_id in {c.id for c in cards}:
            handle_to_card.setdefault(m.group(1).lower(), set()).add(other.account_id)
    n = 0
    q = select(Transaction).where(
        Transaction.account_id.in_(list(banks)),
        Transaction.direction == "out",
        Transaction.transfer_group_id.is_(None),
        Transaction.txn_type.in_(("transfer", "unclassified")),
    )
    for t in s.scalars(q):
        if not CARD_BILL.search(t.raw_narration or "") or t.splits or t.tag_source == UNLINKED:
            continue
        fam = _family(t.raw_narration)
        options = [c for c in cards if _card_family(c) == fam and c.id in last and t.date > last[c.id].period_to]
        if not options:
            continue
        exact = [c for c in options if last[c.id].closing_paise == t.amount_paise]
        card = None
        if len(exact) == 1:
            card = exact[0]
        elif len(options) == 1:
            card = options[0]
        else:
            m = HANDLE.search(t.raw_narration or "")
            ids = handle_to_card.get(m.group(1).lower(), set()) if m else set()
            hit = [c for c in options if c.id in ids]
            card = hit[0] if len(hit) == 1 else None
        if not card:
            continue
        gid = str(uuid.uuid4())
        t.transfer_group_id, t.txn_type, t.category_id, t.ai_suggestion = gid, "transfer", None, ""
        if t.review_status == "needs_review":
            t.review_status = "auto_ok"
        bank = banks[t.account_id]
        s.add(
            Transaction(
                account_id=card.id,
                date=t.date,
                amount_paise=t.amount_paise,
                direction="in",
                txn_type="transfer",
                raw_narration=f"Bill paid from {bank.name}: {t.raw_narration}",
                description="",
                transfer_group_id=gid,
                tag_source=MIRROR,
                review_status="auto_ok",
                note=f"Paid after the {last[card.id].period_to:%d %b} statement — replaced by the next statement",
            )
        )
        n += 1
    s.flush()
    return n


def drop_card_mirrors(s, acct_id: int, start, end) -> int:
    """A new card statement covers these dates: its own payment rows replace the mirrors (auto_link re-pairs)."""
    n = 0
    for m in s.scalars(
        select(Transaction).where(
            Transaction.account_id == acct_id,
            Transaction.tag_source == MIRROR,
            Transaction.date >= start,
            Transaction.date <= end,
        )
    ):
        for b in s.scalars(
            select(Transaction).where(Transaction.transfer_group_id == m.transfer_group_id, Transaction.id != m.id)
        ):
            b.transfer_group_id = None
        s.delete(m)
        n += 1
    s.flush()
    return n


def unlink(s, gid: str) -> int:
    rows = list(s.scalars(select(Transaction).where(Transaction.transfer_group_id == gid)))
    mirrors = [t for t in rows if t.tag_source == MIRROR]
    if mirrors:  # D63: undo a card mirror = remove it, the bank row stays
        for t in rows:
            if t.tag_source == MIRROR:
                s.delete(t)
            else:
                _undone(t)
        return len(rows)
    if any(t.import_id is None for t in rows):
        return 0  # manual two-sided entries: delete/edit them instead
    for t in rows:
        _undone(t)
    return len(rows)


def _undone(t: Transaction) -> None:
    """The owner said this is not that transfer: it goes back to the Inbox as theirs to answer, and stays unlinked
    (left as a transfer, it counted nowhere and the next import linked it again)."""
    t.transfer_group_id, t.txn_type, t.category_id = None, "unclassified", None
    t.review_status, t.tag_source = "needs_review", UNLINKED


def fix_card_bill_repayments(s) -> dict:
    """D81: a card bill paid from your bank is a transfer to your card, not 'repaid a loan to a person'.
    Bank rows to SBI Card / SBM Bank typed borrowed_repayment (and your payee rules saying so) become transfers,
    then pair with the card statement's 'payment received' row. Idempotent: runs every start."""
    from pfos.db.models import Rule
    from pfos.tagging.counterparty import extract

    banks = [a.id for a in s.scalars(select(Account).where(Account.kind.in_(("bank", "cash"))))]
    n = 0
    keys = set()
    for t in s.scalars(
        select(Transaction).where(
            Transaction.account_id.in_(banks),
            Transaction.direction == "out",
            Transaction.txn_type == "borrowed_repayment",
            Transaction.transfer_group_id.is_(None),
        )
    ):
        if not CARD_BILL.search(t.raw_narration or "") or t.splits:
            continue
        t.txn_type, t.category_id = "transfer", None
        t.note = "Card bill payment (was 'repaid a loan')"
        keys.add(t.counterparty_key or extract(t.raw_narration).key)
        n += 1
    r = 0
    for rule in s.scalars(select(Rule).where(Rule.txn_type == "borrowed_repayment", Rule.direction == "out")):
        if rule.counterparty_key in keys or CARD_BILL.search(rule.counterparty_name or ""):
            rule.txn_type, rule.category_id = "transfer", None
            r += 1
    s.flush()
    linked = auto_link(s)["linked"] if n else 0
    return {"rows": n, "rules": r, "linked": linked}
