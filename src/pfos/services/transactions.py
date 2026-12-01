"""Create, update and delete transactions (manual entry). Pair types create two linked rows."""

import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select

from pfos.db.models import Account, Category, DecisionRow, Tag, Transaction, TransactionSplit
from pfos.domain.types import PAIR_TYPES, TXN_TYPES


class ValidationError(ValueError):
    pass


@dataclass
class TxnInput:
    txn_type: str
    date: date
    amount_paise: int
    account_id: int  # main account ("from" for pair types)
    to_account_id: int | None = None  # pair types only
    category_id: int | None = None
    description: str = ""
    payment_method: str = "other"
    note: str = ""
    tags: list = field(default_factory=list)
    splits: list = field(default_factory=list)  # [(category_id, paise)]
    one_sided_direction: str | None = None  # imported rows: keep the statement's direction, no second account


def validate(s, inp: TxnInput):
    if inp.txn_type not in TXN_TYPES:
        raise ValidationError("Unknown transaction type.")
    tt = TXN_TYPES[inp.txn_type]
    if inp.amount_paise <= 0:
        raise ValidationError("Amount must be more than zero.")
    acct = s.get(Account, inp.account_id)
    if not acct:
        raise ValidationError("Choose an account.")
    if inp.one_sided_direction:
        d = tt.direction
        if d not in ("pair", "any") and d != inp.one_sided_direction:
            word = "in" if inp.one_sided_direction == "in" else "out"
            raise ValidationError(
                f"This is money {word} on the statement; '{tt.label}' is money "
                f"{'in' if d == 'in' else 'out'}. Choose a type that fits."
            )
    if inp.txn_type in PAIR_TYPES and not inp.one_sided_direction:
        if not inp.to_account_id:
            raise ValidationError("Choose the 'to' account.")
        if inp.to_account_id == inp.account_id:
            raise ValidationError("'From' and 'to' must be different accounts.")
        if not s.get(Account, inp.to_account_id):
            raise ValidationError("Choose the 'to' account.")
        if inp.splits:
            raise ValidationError("Transfers and investments can't be split.")
    elif tt.category_kind:
        if inp.splits:
            total = sum(a for _, a in inp.splits)
            if total != inp.amount_paise:
                raise ValidationError(f"Split parts add up to ₹{total / 100:,.2f}, not ₹{inp.amount_paise / 100:,.2f}.")
            for cid, amt in inp.splits:
                if amt <= 0:
                    raise ValidationError("Each split part must be more than zero.")
                _check_category(s, cid, tt.category_kind)
        else:
            _check_category(s, inp.category_id, tt.category_kind)


def _check_category(s, cid, kind):
    c = s.get(Category, cid) if cid else None
    if not c:
        raise ValidationError("Choose a category.")
    if c.kind != kind:
        raise ValidationError(f"Choose an {kind} category.")


def _get_tags(s, names):
    tags = []
    for n in {n.strip() for n in names if n.strip()}:
        t = s.scalar(select(Tag).where(Tag.name == n)) or Tag(name=n)
        s.add(t)
        tags.append(t)
    return tags


def create(s, inp: TxnInput) -> list:
    validate(s, inp)
    tt = TXN_TYPES[inp.txn_type]
    common = dict(
        date=inp.date,
        amount_paise=inp.amount_paise,
        txn_type=inp.txn_type,
        description=inp.description.strip(),
        payment_method=inp.payment_method,
        note=inp.note.strip(),
        tag_source="manual",
        review_status="reviewed",
    )
    rows = []
    if inp.one_sided_direction:
        t = Transaction(
            account_id=inp.account_id,
            direction=inp.one_sided_direction,
            category_id=None if inp.splits else (inp.category_id if tt.category_kind else None),
            **common,
        )
        t.splits = [TransactionSplit(category_id=c, amount_paise=a) for c, a in inp.splits]
        rows.append(t)
    elif inp.txn_type in PAIR_TYPES:
        gid = str(uuid.uuid4())
        rows.append(Transaction(account_id=inp.account_id, direction="out", transfer_group_id=gid, **common))
        rows.append(Transaction(account_id=inp.to_account_id, direction="in", transfer_group_id=gid, **common))
    else:
        t = Transaction(
            account_id=inp.account_id,
            direction=tt.direction,
            category_id=None if inp.splits else inp.category_id,
            **common,
        )
        t.splits = [TransactionSplit(category_id=c, amount_paise=a) for c, a in inp.splits]
        rows.append(t)
    tags = _get_tags(s, inp.tags)
    for r in rows:
        r.tags = list(tags)
        s.add(r)
    s.flush()
    return rows


def group(s, txn: Transaction) -> list:
    if txn.transfer_group_id:
        return list(
            s.scalars(
                select(Transaction)
                .where(Transaction.transfer_group_id == txn.transfer_group_id)
                .order_by(Transaction.direction.desc())
            )
        )  # out first
    return [txn]


def to_input(s, txn: Transaction) -> TxnInput:
    rows = group(s, txn)
    out = next((r for r in rows if r.direction == "out"), rows[0])
    inn = next((r for r in rows if r.direction == "in" and r is not out), None)
    return TxnInput(
        txn_type=txn.txn_type,
        date=txn.date,
        amount_paise=txn.amount_paise,
        account_id=out.account_id if txn.transfer_group_id else txn.account_id,
        to_account_id=inn.account_id if inn else None,
        category_id=txn.category_id,
        description=txn.description,
        payment_method=txn.payment_method,
        note=txn.note,
        tags=[t.name for t in txn.tags],
        splits=[(sp.category_id, sp.amount_paise) for sp in txn.splits],
        one_sided_direction=txn.direction if (txn.import_id and not txn.transfer_group_id) else None,
    )


def update(s, txn: Transaction, inp: TxnInput) -> list:
    """Replace a transaction (or both sides of a pair) keeping its original narration and import link."""
    validate(s, inp)
    old = group(s, txn)
    fields = ("raw_narration", "import_id", "reference", "fingerprint", "value_date", "is_emi_conversion")
    # Imported details belong to the statement row they came from: match by account (then direction).
    keep = [(r.account_id, r.direction, {k: getattr(r, k) for k in fields}, _decisions_of(s, r)) for r in old]
    for r in old:
        s.delete(r)
    s.flush()
    rows = create(s, inp)
    s.flush()
    used = set()
    for acct, direction, values, history in keep:
        target = next(
            (r for r in rows if id(r) not in used and r.account_id == acct and r.direction == direction), None
        ) or next((r for r in rows if id(r) not in used and r.account_id == acct), None)
        if target is None:
            continue
        used.add(id(target))
        for k, v in values.items():
            setattr(target, k, v)
        for d in history:  # the line's decision record moves with it (Parakh: append-only history)
            s.add(DecisionRow(transaction_id=target.id, **d))
    return rows


def _decisions_of(s, t: Transaction) -> list[dict]:
    cols = ("layer", "key", "txn_type", "category_id", "confidence", "why", "source_ref", "saved", "created_at")
    rows = s.scalars(select(DecisionRow).where(DecisionRow.transaction_id == t.id).order_by(DecisionRow.id))
    return [{c: getattr(d, c) for c in cols} for d in rows]


def delete(s, txn: Transaction) -> int:
    rows = group(s, txn)
    for r in rows:
        s.delete(r)
    return len(rows)
