"""First run for a new person: profile -> tour -> accounts -> statements -> reading (rules + local AI) -> people
-> the ledger and a statement for the whole imported period.

The step is kept in settings ("onboarding"). An install that never ran onboarding (no key) is treated
as done, so existing data is never pushed back through it.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select

from pfos import settings_store
from pfos.db.ledger_tables import RelationRow, RoutingRuleRow
from pfos.db.models import Account, Category, Rule, Transaction
from pfos.importers import registry
from pfos.ledger.fx import CURRENCIES
from pfos.tagging import learned

STEPS = [
    ("profile", "Profile"),
    ("tour", "Tour"),
    ("accounts", "Accounts"),
    ("statements", "Statements"),
    ("read", "Reading"),
    ("people", "People"),
    ("done", "Your statement"),
]
ORDER = [k for k, _ in STEPS]
KEY = "onboarding"


def step() -> str:
    return settings_store.get(KEY, "") or ""


def active() -> bool:
    return step() not in ("", "finished")


def reach(name: str) -> None:
    """Move forward to a step (never back)."""
    cur = step()
    if cur == "finished":
        return
    if cur not in ORDER or ORDER.index(name) > ORDER.index(cur):
        settings_store.set(KEY, name)


def finish() -> None:
    settings_store.set(KEY, "finished")


# ---------------------------------------------------------------- accounts
# key, group, label, account fields; source_parser "" = read from a CSV/Excel export
PRESETS = [
    ("sbi", "Bank accounts", "SBI", dict(name="SBI savings", kind="bank", institution="SBI", source_parser="sbi_bank")),
    (
        "idfc",
        "Bank accounts",
        "IDFC First",
        dict(name="IDFC First savings", kind="bank", institution="IDFC First", source_parser="idfc_bank"),
    ),
    (
        "kotak",
        "Bank accounts",
        "Kotak",
        dict(name="Kotak savings", kind="bank", institution="Kotak", source_parser="kotak_bank"),
    ),
    (
        "hdfc",
        "Bank accounts",
        "HDFC Bank",
        dict(name="HDFC savings", kind="bank", institution="HDFC Bank", source_parser="generic_bank"),
    ),
    (
        "icici",
        "Bank accounts",
        "ICICI Bank",
        dict(name="ICICI savings", kind="bank", institution="ICICI Bank", source_parser="generic_bank"),
    ),
    (
        "axis",
        "Bank accounts",
        "Axis Bank",
        dict(name="Axis savings", kind="bank", institution="Axis Bank", source_parser="generic_bank"),
    ),
    (
        "sbicard",
        "Credit cards",
        "SBI Card",
        dict(name="SBI credit card", kind="credit_card", institution="SBI Card", source_parser="sbi_card"),
    ),
    (
        "zet",
        "Credit cards",
        "SBM ZET",
        dict(name="SBM ZET card", kind="credit_card", institution="SBM Bank", source_parser="sbm_zet_card"),
    ),
    (
        "novio",
        "Credit cards",
        "SBM novio",
        dict(name="SBM novio card", kind="credit_card", institution="SBM Bank", source_parser="sbm_novio_card"),
    ),
    (
        "hdfccard",
        "Credit cards",
        "HDFC credit card",
        dict(name="HDFC credit card", kind="credit_card", institution="HDFC Bank", source_parser="generic_card"),
    ),
    (
        "icicicard",
        "Credit cards",
        "ICICI credit card",
        dict(name="ICICI credit card", kind="credit_card", institution="ICICI Bank", source_parser="generic_card"),
    ),
    (
        "axiscard",
        "Credit cards",
        "Axis credit card",
        dict(name="Axis credit card", kind="credit_card", institution="Axis Bank", source_parser="generic_card"),
    ),
    (
        "indstocks",
        "Stocks",
        "INDmoney, Indian stocks",
        dict(
            name="INDmoney Indian stocks",
            kind="investment",
            institution="INDmoney",
            source_parser="indmoney_equity",
            asset_class="in_stocks",
        ),
    ),
    (
        "indus",
        "Stocks",
        "INDmoney, US stocks",
        dict(
            name="INDmoney US stocks",
            kind="investment",
            institution="INDmoney",
            source_parser="indmoney_us",
            asset_class="us_stocks",
        ),
    ),
    (
        "zerodha",
        "Stocks",
        "Zerodha",
        dict(
            name="Zerodha stocks",
            kind="investment",
            institution="Zerodha",
            source_parser="manual",
            asset_class="in_stocks",
        ),
    ),
    (
        "groww",
        "Stocks",
        "Groww",
        dict(
            name="Groww stocks", kind="investment", institution="Groww", source_parser="manual", asset_class="in_stocks"
        ),
    ),
    (
        "mf",
        "Mutual funds",
        "All mutual funds (CAMS + KFintech statement, any app)",
        dict(
            name="Mutual funds",
            kind="investment",
            institution="CAMS / KFintech",
            source_parser="indmoney_mf",
            asset_class="mutual_funds",
        ),
    ),
    (
        "coindcx",
        "Crypto",
        "CoinDCX",
        dict(name="CoinDCX", kind="crypto", institution="CoinDCX", source_parser="coindcx", asset_class="crypto"),
    ),
    (
        "bonds",
        "Bonds and fixed deposits",
        "Bonds (value typed in by you)",
        dict(name="Bonds", kind="investment", institution="", source_parser="manual", asset_class="bonds"),
    ),
    (
        "fd",
        "Bonds and fixed deposits",
        "Fixed deposit",
        dict(name="Fixed deposit", kind="fd", institution="", source_parser="manual"),
    ),
    ("cash", "Cash", "Cash I spend", dict(name="Cash", kind="cash", institution="", source_parser="manual")),
]
GROUPS = list(dict.fromkeys(g for _, g, _, _ in PRESETS))
KINDS = {  # what a typed-in account can be
    "bank": "Bank account",
    "credit_card": "Credit card",
    "investment": "Investment",
    "crypto": "Crypto",
    "fd": "Fixed deposit",
    "cash": "Cash",
}


def how(fields: dict) -> str:
    """How this account's data comes in, in plain words."""
    src = fields.get("source_parser") or ""
    if src == registry.MANUAL or not src:
        return "you type the value"
    if src in registry.GENERIC:
        return "PDF, CSV or Excel"
    return "reads its PDF"


def picker(s) -> list:
    """[(group, [(key, label, fields, how, already_added)])] for the accounts step."""
    have = {a.name for a in s.scalars(select(Account))}
    out = []
    for g in GROUPS:
        out.append((g, [(k, lab, f, how(f), f["name"] in have) for k, gg, lab, f in PRESETS if gg == g]))
    return out


@dataclass
class Other:
    """An account typed in by hand: any bank, card or investment, in any currency."""

    name: str
    kind: str
    currency: str = "INR"
    typed: bool = False  # True: no statements, the owner types the balance or value
    value_minor: int = 0
    as_of: date | None = None
    institution: str = ""


def create_accounts(s, keys, others: list[Other] | None = None, start: date | None = None) -> int:
    """Create the picked accounts (skips names that exist). Returns how many."""
    start = start or date(date.today().year - 1, 4, 1)  # opening balances come from the first statement
    have = {a.name for a in s.scalars(select(Account))}
    top = s.scalar(select(func.max(Account.sort_order))) or 0
    n = 0
    specs = [(dict(f), start) for k, _, _, f in PRESETS if k in set(keys)]
    for o in others or []:
        if not o.name.strip() or o.kind not in KINDS:
            continue
        f: dict = dict(
            name=o.name.strip()[:100],
            kind=o.kind,
            institution=o.institution.strip()[:100],
            currency=o.currency if o.currency in CURRENCIES else "INR",
            source_parser=registry.MANUAL if o.typed else registry.default_source(o.kind),
        )
        if o.typed:
            f["opening_balance_paise"] = o.value_minor
        specs.append((f, (o.as_of or date.today()) if o.typed else start))
    for f, opened in specs:
        if f["name"] in have:
            continue
        top += 1
        s.add(Account(opening_date=opened, sort_order=top, **f))
        have.add(f["name"])
        n += 1
    s.flush()
    return n


# ---------------------------------------------------------------- reading
def reading(s) -> dict:
    rows = list(s.scalars(select(Transaction)))
    per: dict[int, dict[str, Any]] = defaultdict(lambda: {"n": 0, "first": None, "last": None, "tagged": 0, "open": 0})
    for t in rows:
        p = per[t.account_id]
        p["n"] += 1
        p["first"] = min(p["first"] or t.date, t.date)
        p["last"] = max(p["last"] or t.date, t.date)
        if t.txn_type == "unclassified" or t.review_status == "needs_review":
            p["open"] += 1
        else:
            p["tagged"] += 1
    names = {a.id: a.name for a in s.scalars(select(Account))}
    accounts = [dict(name=names.get(aid, "?"), **v) for aid, v in per.items()]
    accounts.sort(key=lambda x: -x["n"])
    return {
        "accounts": accounts,
        "total": len(rows),
        "tagged": sum(a["tagged"] for a in accounts),
        "open": sum(a["open"] for a in accounts),
        "by_source": dict(
            s.execute(select(Transaction.tag_source, func.count()).group_by(Transaction.tag_source)).tuples().all()
        ),
    }


# ---------------------------------------------------------------- people
RELATIONS = [
    ("family", "Family"),
    ("friend", "Friend"),
    ("me", "My own account"),
    ("work", "Work or business"),
    ("other", "Someone else"),
]
FAMILY_OUT, FAMILY_IN = "Family", "From family"
UNDECIDED = {"unclassified", "lent", "lent_repayment", "borrowed", "borrowed_repayment", "transfer"}


def people_candidates(s, limit: int = 40) -> list[dict]:
    """Payees that look like people, most money first, with any answer already given."""
    rel = dict(s.execute(select(RelationRow.counterparty_key, RelationRow.relation)).tuples().all())
    agg: dict[str, dict] = {}
    upi_default = s.scalar(select(Category.id).where(Category.name == "UPI Payment", Category.parent_id.is_(None)))
    for t in s.scalars(select(Transaction).where(Transaction.counterparty_key != "")):
        undecided = t.txn_type in UNDECIDED or (upi_default is not None and t.category_id == upi_default)
        if not (t.counterparty_kind == "person" or ((t.raw_narration or "").upper().startswith("UPI") and undecided)):
            continue  # shops and companies the rules already know
        a = agg.setdefault(
            t.counterparty_key,
            {
                "key": t.counterparty_key,
                "name": t.counterparty_name or t.counterparty_key,
                "out": 0,
                "in": 0,
                "n": 0,
                "last": t.date,
                "sample": t.raw_narration or "",
            },
        )
        a["n"] += 1
        a["out" if t.direction == "out" else "in"] += t.amount_paise
        if t.date >= a["last"]:
            a["last"], a["sample"] = t.date, t.raw_narration or ""
    out = sorted(agg.values(), key=lambda a: -(a["out"] + a["in"]))[:limit]
    for a in out:
        a["relation"] = rel.get(a["key"], "")
    return out


def _category(s, name: str, kind: str) -> Category:
    c = s.scalar(select(Category).where(Category.name == name, Category.kind == kind, Category.parent_id.is_(None)))
    if c is None:
        top = s.scalar(select(func.max(Category.sort_order))) or 0
        c = Category(name=name, kind=kind, sort_order=top + 1)
        s.add(c)
        s.flush()
    return c


def _rule(s, key: str, name: str, direction: str, txn_type: str, category_id: int | None) -> int:
    r = s.scalar(select(Rule).where(Rule.counterparty_key == key, Rule.direction == direction, Rule.account_kind == ""))
    if r is None:
        r = Rule(
            counterparty_key=key,
            counterparty_name=name[:80],
            direction=direction,
            account_kind="",
            txn_type=txn_type,
            category_id=category_id,
        )
        s.add(r)
    else:
        r.txn_type, r.category_id, r.is_enabled = txn_type, category_id, True
    s.flush()
    return learned.apply_rule(s, r)


def set_relation(s, key: str, relation: str, name: str = "") -> int:
    """Remember who a payee is and turn it into rules. Returns how many rows changed."""
    if relation not in dict(RELATIONS):
        return 0
    row = s.scalar(select(RelationRow).where(RelationRow.counterparty_key == key))
    if row is None:
        s.add(RelationRow(counterparty_key=key, relation=relation))
    else:
        row.relation = relation
    name = name or key
    if relation == "family":  # money to family is spending on family, money from family is income
        return _rule(s, key, name, "out", "expense", _category(s, FAMILY_OUT, "expense").id) + _rule(
            s, key, name, "in", "income", _category(s, FAMILY_IN, "income").id
        )
    if relation == "friend":  # big amounts are loans and repayments; bill shares are asked in the Inbox
        return _rule(s, key, name, "out", "lent", None) + _rule(s, key, name, "in", "lent_repayment", None)
    if relation == "me":  # an account of mine that is not in the app
        for d in ("out", "in"):
            rr = s.scalar(
                select(RoutingRuleRow).where(RoutingRuleRow.counterparty_key == key, RoutingRuleRow.direction == d)
            )
            if rr is None:
                s.add(
                    RoutingRuleRow(
                        counterparty_key=key,
                        direction=d,
                        target_code="Assets:OtherAccounts",
                        label="My own account not in the app",
                    )
                )
        return _rule(s, key, name, "out", "transfer", None) + _rule(s, key, name, "in", "transfer", None)
    return 0
