"""Account operations."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from pfos.db.models import Account, Transaction
from pfos.domain.calculations import account_balance

# Owner's accounts (V0 BR §3). Created on request from the Accounts page; balances entered after.
OWNER_ACCOUNTS = [
    dict(name="SBI savings", kind="bank", institution="SBI", source_parser="sbi_bank"),
    dict(name="IDFC First savings", kind="bank", institution="IDFC First", source_parser="idfc_bank"),
    dict(name="Kotak savings", kind="bank", institution="Kotak", source_parser="kotak_bank"),
    dict(name="Cash", kind="cash", institution=""),
    dict(name="SBI Flipkart card", kind="credit_card", institution="SBI Card", source_parser="sbi_card"),
    dict(name="SBM ZET FD", kind="fd", institution="SBM Bank"),
    dict(name="SBM novio FD", kind="fd", institution="SBM Bank"),
    dict(
        name="SBM ZET card", kind="credit_card", institution="SBM Bank", source_parser="sbm_zet_card", link="SBM ZET FD"
    ),
    dict(
        name="SBM novio card",
        kind="credit_card",
        institution="SBM Bank",
        source_parser="sbm_novio_card",
        link="SBM novio FD",
    ),
    dict(
        name="INDmoney Indian stocks",
        kind="investment",
        institution="INDmoney",
        source_parser="indmoney_equity",
        asset_class="in_stocks",
    ),
    dict(
        name="INDmoney Mutual funds",
        kind="investment",
        institution="INDmoney",
        source_parser="indmoney_mf",
        asset_class="mutual_funds",
    ),
    dict(
        name="INDmoney US stocks",
        kind="investment",
        institution="INDmoney",
        source_parser="indmoney_us",
        asset_class="us_stocks",
    ),
    dict(name="CoinDCX", kind="crypto", institution="CoinDCX", source_parser="coindcx", asset_class="crypto"),
]


def list_accounts(s, include_archived=False):
    q = select(Account).order_by(Account.sort_order, Account.id)
    if not include_archived:
        q = q.where(Account.is_archived.is_(False))
    return list(s.scalars(q))


def balances(s, accounts=None, as_of=None) -> dict:
    accounts = accounts if accounts is not None else list_accounts(s, include_archived=True)
    txns = list(s.scalars(select(Transaction).options(selectinload(Transaction.splits))))
    by_account: dict = {}
    for t in txns:
        by_account.setdefault(t.account_id, []).append(t)
    return {a.id: account_balance(a, by_account.get(a.id, ()), as_of) for a in accounts}


def create_owner_accounts(s, opening_date: date) -> int:
    """Create any of the owner's standard accounts that don't exist yet. Returns count created."""
    existing = {a.name: a for a in s.scalars(select(Account))}
    created = 0
    for i, spec in enumerate(OWNER_ACCOUNTS):
        spec = dict(spec)
        link = spec.pop("link", None)
        if spec["name"] in existing:
            continue
        a = Account(opening_date=opening_date, sort_order=i, **spec)
        if link and link in existing:
            a.linked_account = existing[link]
        s.add(a)
        s.flush()
        existing[a.name] = a
        created += 1
    return created
