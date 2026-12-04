"""The screens' data answers with and without a ledger, the ledger's month and account lines are right, and
answers in the Inbox come back to the Inbox."""

from datetime import date

import pytest

from pfos.db.models import Account, Category, Transaction
from pfos.legacy import v0
from pfos.views import ledger_view as lv

SCREENS = ["/api/v1/today", "/api/v1/inbox", "/api/v1/people", "/api/v1/investments", "/api/v1/plan",
           "/api/v1/reports", "/api/v1/imports", "/api/v1/settings"]  # fmt: skip


def seed(s):
    d = date(2026, 11, 1)
    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=50000_00, opening_date=d)
    s.add(sbi)
    s.flush()
    food = Category(name="Food", kind="expense")
    salary = Category(name="Salary", kind="income")
    s.add_all([food, salary])
    s.flush()
    rows = [
        (2, 30000_00, "in", "income", salary.id, "ACME", "NEFT CR ACME SALARY"),
        (3, 1200_00, "out", "expense", food.id, "SWIGGY", "UPI/DR/1/SWIGGY/x"),
        (5, 5000_00, "out", "investment", None, "PAYGATE", "UPI/DR/2/PAYGATE/x"),
    ]
    for day, amt, direction, kind, cat, key, text in rows:
        s.add(
            Transaction(
                account_id=sbi.id,
                date=date(2026, 11, day),
                amount_paise=amt,
                direction=direction,
                txn_type=kind,
                category_id=cat,
                counterparty_key=key,
                counterparty_name=key.title(),
                raw_narration=text,
            )
        )


@pytest.mark.parametrize("path", SCREENS)
def test_screens_answer_without_a_ledger(logged_in, path):
    assert logged_in.get(path).status_code == 200, path


def test_every_view_renders_on_a_converted_book(logged_in):
    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    for path in [*SCREENS, "/api/v1/money/accounts", "/api/v1/transactions", "/api/v1/budgets", "/api/v1/goals",
                 "/api/v1/insights"]:  # fmt: skip
        assert logged_in.get(path).status_code == 200, path
    today = logged_in.get("/api/v1/today", params={"month": "2026-11"}).json()
    assert len(today["accounts"]) == 1 and today["income"] == 30000_00
    accts = logged_in.get("/api/v1/money/accounts").json()["accounts"]
    assert [a["name"] for a in accts] == ["SBI savings"]
    asked = logged_in.get(f"/api/v1/money/accounts/{accts[0]['id']}/lines", params={"f": "ask"}).json()["lines"]
    assert len(asked) == 1  # the unmatched platform payment
    waiting = [q for q in logged_in.get("/api/v1/inbox").json()["questions"] if q["kind"] == "waiting"]
    assert waiting[0]["group"] == "Where money went or came from" and waiting[0]["title"] == "PAYGATE"


def test_inbox_answer_comes_back_to_the_inbox(logged_in):
    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    r = logged_in.post(
        "/ledger/waiting",
        data={"key": "PAYGATE", "direction": "out", "target": "Assets:Invest:Wallet:INDmoney", "next": "/inbox"},
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith("/inbox?msg=")
    r = logged_in.post("/ledger/waiting", data={"direction": "out", "target": ""}, follow_redirects=False)
    assert r.headers["location"].startswith("/ledger/waiting?msg=")  # an old address: it opens the Inbox
    assert (
        logged_in.get(r.headers["location"], follow_redirects=False).headers["location"].startswith("/app/inbox?msg=")
    )


def test_month_from_the_ledger(client):
    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    with session_scope() as s:
        m = lv.month(s, date(2026, 11, 1), date(2026, 11, 30))
        assert m.income_paise == 30000_00
        assert dict(m.spend) == {"Food": 1200_00}
        accts = lv.my_accounts(s)
        assert [a.name for a in accts] == ["SBI savings"]
        assert accts[0].balance_paise == (50000 + 30000 - 1200 - 5000) * 100
        lines = lv.account_lines(s, accts[0].code)
        assert lines[0].date == date(2026, 11, 5) and lines[0].kind == "ask" and lines[0].amount_paise == -5000_00
        assert lines[0].balance_paise == accts[0].balance_paise


def test_fold_keeps_five_and_groups_the_rest():
    spend = [(str(i), 10 - i) for i in range(8)]
    assert lv.fold(spend) == [*spend[:5], ("Everything else", 5 + 4 + 3)]
    assert lv.fold(spend[:6]) == spend[:6]


def test_stylesheet_url_changes_with_the_file(client):
    client.post("/setup", data={"name": "Asha Verma", "pin": "4321", "confirm": "4321"})
    client.post("/logout")
    assert "/static/app.css?v=" in client.get("/login").text  # a new version is never hidden by a saved copy


def test_card_lines_show_purchases_as_money_out(client):
    from pfos.db.session import session_scope

    with session_scope() as s:
        card = Account(name="Any card", kind="credit_card", opening_balance_paise=0, opening_date=date(2026, 11, 1))
        s.add(card)
        s.flush()
        s.add(
            Transaction(
                account_id=card.id,
                date=date(2026, 11, 3),
                amount_paise=2000_00,
                direction="out",
                txn_type="unclassified",
                raw_narration="SHOP",
            )
        )
    with session_scope() as s:
        v0.convert(s)
    with session_scope() as s:
        acct = next(a for a in lv.my_accounts(s) if a.name == "Any card")
        line = lv.account_lines(s, acct.code)[0]
        assert line.amount_paise == -2000_00 and line.balance_paise == 2000_00 and acct.balance_paise == 2000_00
