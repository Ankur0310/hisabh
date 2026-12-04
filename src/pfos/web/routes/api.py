"""JSON for the new React screens (frontend/). Same data as the HTML pages, read from the ledger.

Every path is under /api/v1 and needs the same PIN session as the pages; without one the answer is a 401,
not a redirect, so the screen can show its own lock. Money is in rupees (paise / 100) to match the screens.
"""

from datetime import date

from fastapi import APIRouter, HTTPException

from pfos import config
from pfos.db.session import session_scope
from pfos.services import recurring as rec_svc
from pfos.views import ledger_view as lv

router = APIRouter(prefix="/api/v1")

PER_PAGE = 50

TYPES = {  # ledger group -> the screen's account type
    "Bank accounts": "bank",
    "Cash": "bank",
    "Fixed deposits": "bank",
    "Cards": "credit_card",
    "Investments": "investment",
    "Loans": "loan",
}

KINDS = {"in": "Income", "out": "Expense", "move": "Transfer", "ask": "Expense"}


def _rupees(paise: int) -> float:
    return round(paise / 100, 2)


def _label(d: date | None) -> str:
    return d.strftime("%d %b %Y").lstrip("0") if d else ""


def _account(a: lv.AccountLine) -> dict:
    return {
        "id": a.code,
        "name": a.name,
        "institution": a.group,
        "type": TYPES.get(a.group, "bank"),
        "group": a.group,
        "balance": _rupees(a.balance_paise),
        "isLiability": a.is_liability,
        "currency": a.currency,
        "ownBalance": _rupees(a.own_minor),
        "subtitle": f"Statement till {_label(a.as_of)}" if a.as_of else a.group,
        "lastUpdated": _label(a.as_of),
    }


def _line(x: lv.Line, a: lv.AccountLine) -> dict:
    category, _, sub = x.goes_to.partition(" › ")
    return {
        "id": str(x.entry_id),
        "date": x.date.isoformat(),
        "dateLabel": _label(x.date),
        "payee": x.title,
        "rawNarration": x.text,
        "amount": _rupees(abs(x.amount_paise)),
        "direction": "in" if x.amount_paise > 0 else "out",
        "kind": KINDS.get(x.kind, "Expense"),
        "lineKind": x.kind,  # in | out | move | ask
        "needsAnswer": x.kind == "ask",
        "accountId": a.code,
        "accountName": a.name,
        "category": category if x.category else x.goes_to,
        "subcategory": sub if x.category and sub else None,
        "isCategory": x.category,
        "balanceAfter": _rupees(x.balance_paise),
        "interest": _rupees(x.interest_paise) if x.interest_paise else None,
        "fromSms": x.from_sms,
    }


@router.get("/me")
def me() -> dict:
    from pfos import settings_store
    from pfos.views import inbox

    return {
        "app": config.APP_NAME,
        "device": config.DEVICE,
        "name": settings_store.get("owner_name") or "",
        "questions": inbox.badge(),
    }


@router.get("/money/accounts")
def money_accounts() -> dict:
    with session_scope() as s:
        accts = lv.my_accounts(s) if lv.has_ledger(s) else []
        owed, owe = lv.people_totals(s)
        coming = [
            {
                "payee": x["item"].name,
                "date": x["date"].isoformat(),
                "dateLabel": x["date"].strftime("%d %b"),
                "state": x["state"],
                "amount": _rupees(x["item"].amount_paise),
                "direction": x["item"].direction,
            }
            for x in rec_svc.upcoming(s)
        ]
        return {
            "accounts": [_account(a) for a in accts],
            "netWorth": _rupees(lv.total_paise(accts) + owed - owe),
            "accountsTotal": _rupees(lv.total_paise(accts)),
            "friendsOwe": _rupees(owed),
            "youOwe": _rupees(owe),
            "comingUp": coming,
        }


@router.get("/money/accounts/{code:path}/lines")
def money_lines(code: str, f: str = "", page: int = 1) -> dict:
    """The account's lines, newest first, PER_PAGE at a time; f = in | out | move | ask."""
    with session_scope() as s:
        a = next((x for x in lv.my_accounts(s) if x.code == code), None)
        if a is None:
            raise HTTPException(404, "No such account")
        history = lv.balance_points(s, code)
        if f:
            every = [x for x in lv.account_lines(s, code, limit=len(history)) if x.kind == f]
            total = len(every)
        else:
            total = len(history)
        pages = max(1, -(-total // PER_PAGE))
        page = min(max(1, page), pages)
        if f:
            shown = every[(page - 1) * PER_PAGE : page * PER_PAGE]
        else:
            shown = lv.account_lines(s, code, limit=PER_PAGE, offset=(page - 1) * PER_PAGE)
        return {
            "account": _account(a),
            "lines": [_line(x, a) for x in shown],
            "total": total,
            "page": page,
            "pages": pages,
            "points": [{"date": d.isoformat(), "balance": _rupees(b)} for d, b in _thin(history)],
        }


def _thin(points: list[tuple[date, int]], keep: int = 120) -> list[tuple[date, int]]:
    """One point per day (the day's last balance), then at most `keep` of them for the chart."""
    by_day: dict[date, int] = {}
    for d, b in points:
        by_day[d] = b
    days = sorted(by_day.items())
    if len(days) <= keep:
        return days
    step = len(days) / keep
    out = [days[int(i * step)] for i in range(keep)]
    if out[-1] != days[-1]:
        out.append(days[-1])
    return out


TX_PAGE = 100

TYPE_KINDS = {  # transaction type -> the screen's kind
    "income": "Income",
    "refund": "Income",
    "transfer": "Transfer",
    "card_payment": "Transfer",
    "investment": "Investment",
    "lend": "Lending",
    "repay": "Repayment",
    "fee": "Fee",
}


@router.get("/transactions")
def transactions(
    q: str = "", account: str = "", category: str = "", kind: str = "", start: str = "", end: str = "", page: int = 1
):
    """Statement rows across every account, newest first, TX_PAGE at a time. Without dates: the last 90 days.
    account = a ledger account code (as on Money); category = a category name (its sub-categories included);
    kind = transfer: only moves between your own accounts (one line per pair)."""
    from datetime import timedelta

    from sqlalchemy import ColumnElement, or_, select
    from sqlalchemy.orm import selectinload

    from pfos.db.ledger_tables import LedgerAccountRow
    from pfos.db.models import Account, Category, Transaction

    today = date.today()
    try:
        d_start = date.fromisoformat(start) if start else today - timedelta(days=90)
        d_end = date.fromisoformat(end) if end else today
    except ValueError:
        raise HTTPException(400, "Dates are YYYY-MM-DD") from None
    with session_scope() as s:
        codes = dict(
            s.execute(
                select(LedgerAccountRow.legacy_account_id, LedgerAccountRow.code).where(
                    LedgerAccountRow.legacy_account_id.is_not(None)
                )
            )
            .tuples()
            .all()
        )
        stmt = select(Transaction).where(Transaction.date >= d_start, Transaction.date <= d_end)
        if account:
            legacy = [k for k, v in codes.items() if v == account]
            stmt = stmt.where(Transaction.account_id.in_(legacy or [-1]))
        if category:
            ids = [c.id for c in s.scalars(select(Category).where(Category.name == category))]
            kids = [c.id for c in s.scalars(select(Category).where(Category.parent_id.in_(ids or [-1])))]
            stmt = stmt.where(Transaction.category_id.in_(ids + kids or [-1]))
        if kind == "transfer":
            stmt = stmt.where(Transaction.transfer_group_id.is_not(None), Transaction.direction == "out")
        if q.strip():
            like = f"%{q.strip()}%"
            conds: list[ColumnElement[bool]] = [
                Transaction.description.ilike(like),
                Transaction.raw_narration.ilike(like),
                Transaction.counterparty_name.ilike(like),
                Transaction.note.ilike(like),
            ]
            digits = q.strip().replace(",", "").replace("₹", "")
            try:
                conds.append(Transaction.amount_paise == round(float(digits) * 100))
            except ValueError:
                pass
            stmt = stmt.where(or_(*conds))
        page = max(1, page)
        rows = list(
            s.scalars(
                stmt.options(
                    selectinload(Transaction.account),
                    selectinload(Transaction.category).selectinload(Category.parent),
                )
                .order_by(Transaction.date.desc(), Transaction.id.desc())
                .offset((page - 1) * TX_PAGE)
                .limit(TX_PAGE + 1)
            )
        )
        more = len(rows) > TX_PAGE
        groups = [t.transfer_group_id for t in rows[:TX_PAGE] if t.transfer_group_id]
        other_side = {
            gid: name
            for gid, name in s.execute(
                select(Transaction.transfer_group_id, Account.name)
                .join(Account, Account.id == Transaction.account_id)
                .where(Transaction.transfer_group_id.in_(groups or ["-"]), Transaction.direction == "in")
            ).tuples()
        }
        out = []
        for t in rows[:TX_PAGE]:
            c = t.category
            top, sub = (
                (c.parent.name, c.name) if c is not None and c.parent is not None else (c.name if c else "", None)
            )
            out.append(
                {
                    "id": str(t.id),
                    "date": t.date.isoformat(),
                    "dateLabel": _label(t.date),
                    "payee": t.counterparty_name or t.description or t.raw_narration[:48],
                    "fromSms": (t.fingerprint or "").startswith("sms:"),
                    "rawNarration": t.raw_narration or t.description,
                    "amount": _rupees(t.amount_paise),
                    "direction": t.direction,
                    "kind": TYPE_KINDS.get(t.txn_type, "Income" if t.direction == "in" else "Expense"),
                    "needsAnswer": t.review_status == "needs_review",
                    "accountId": codes.get(t.account_id, ""),
                    "accountName": t.account.name if t.account else "",
                    "category": top or ("Needs your answer" if t.review_status == "needs_review" else "Uncategorised"),
                    "subcategory": sub,
                    "isCategory": bool(top),
                    "note": t.note or None,
                    "transferGroup": t.transfer_group_id,
                    "toAccountName": other_side.get(t.transfer_group_id) if t.transfer_group_id else None,
                }
            )
        return {
            "transactions": out,
            "page": page,
            "more": more,
            "start": d_start.isoformat(),
            "end": d_end.isoformat(),
        }


@router.get("/categories")
def category_names() -> dict:
    """Top-level category names, for filters."""
    from sqlalchemy import select

    from pfos.db.models import Category

    with session_scope() as s:
        cats = s.scalars(
            select(Category)
            .where(Category.parent_id.is_(None), Category.is_hidden.is_(False))
            .order_by(Category.kind, Category.sort_order, Category.name)
        )
        return {"categories": [{"name": c.name, "kind": c.kind} for c in cats]}
