"""M1 screens work end to end through the web app."""

from sqlalchemy import select

from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope
from webcheck import owner_accounts


def _ids():
    with session_scope() as s:
        a = {x.name: x.id for x in s.scalars(select(Account))}
        c = {x.name: x.id for x in s.scalars(select(Category))}
    return a, c


def test_owner_accounts_and_api(logged_in):
    assert owner_accounts() == 13
    for path in ["/api/v1/me", "/api/v1/money/accounts", "/api/v1/transactions", "/api/v1/accounts/manage"]:
        assert logged_in.get(path).status_code == 200, path


def test_edit_account_opening_balance(logged_in):
    owner_accounts()
    a, _ = _ids()
    r = logged_in.post(
        f"/api/v1/accounts/{a['SBI savings']}",
        json={
            "name": "SBI savings",
            "kind": "bank",
            "institution": "SBI",
            "last4": "0048",
            "opening_balance": "1,90,598.90",
            "opening_date": "2026-09-01",
        },
    )
    assert r.status_code == 200, r.text
    with session_scope() as s:
        acct = s.get(Account, a["SBI savings"])
        assert acct.opening_balance_paise == 19059890 and acct.opening_date.isoformat() == "2026-09-01"


def test_last4_must_be_4_digits(logged_in):
    r = logged_in.post(
        "/api/v1/accounts",
        json={
            "name": "X",
            "kind": "bank",
            "last4": "40209800048",
            "opening_balance": "0",
            "opening_date": "2026-06-01",
        },
    )
    assert r.status_code == 400 and "exactly 4" in r.text


def _rows(c, **q):
    return c.get("/api/v1/transactions", params=q).json()["transactions"]


def test_add_expense_and_list(logged_in):
    owner_accounts()
    a, c = _ids()
    r = logged_in.post(
        "/api/v1/txn/0",
        json={
            "txn_type": "expense",
            "amount": "237",
            "date": "2026-10-15",
            "account_id": a["SBM ZET card"],
            "category_expense": c["Food Delivery"],
            "description": "Swiggy dinner",
            "payment_method": "upi",
            "tags": "office",
        },
    )
    assert r.status_code == 200, r.text
    rows = _rows(logged_in, start="2026-10-01", end="2026-10-31")
    assert [(x["payee"], x["amount"]) for x in rows] == [("Swiggy dinner", 237)]
    assert len(_rows(logged_in, start="2026-10-01", end="2026-10-31", q="swiggy")) == 1


def test_split(logged_in):
    owner_accounts()
    a, c = _ids()
    data = {
        "txn_type": "expense",
        "amount": "2000",
        "date": "2026-10-15",
        "account_id": a["Cash"],
        "use_splits": "1",
        "split_category": [c["Groceries & Quick Commerce"], c["Miscellaneous"]],
        "split_amount": ["1500", "400"],
        "payment_method": "cash",
    }
    r = logged_in.post("/api/v1/txn/0", json=data)
    assert r.status_code == 400 and "add up" in r.text
    data["split_amount"] = ["1500", "500"]
    assert logged_in.post("/api/v1/txn/0", json=data).status_code == 200
    with session_scope() as s:
        t = s.scalar(select(Transaction))
        assert len(t.splits) == 2 and t.category_id is None


def test_transfer_shows_one_line(logged_in):
    owner_accounts()
    a, _ = _ids()
    logged_in.post(
        "/api/v1/txn/0",
        json={
            "txn_type": "transfer",
            "amount": "10000",
            "date": "2026-10-10",
            "account_id": a["SBI savings"],
            "to_account_id": a["Kotak savings"],
            "description": "Move to Kotak",
            "payment_method": "imps",
        },
    )
    rows = _rows(logged_in, start="2026-10-01", end="2026-10-31", kind="transfer")
    assert [(x["accountName"], x["toAccountName"]) for x in rows] == [("SBI savings", "Kotak savings")]


def test_categories_add_rename_hide(logged_in):
    logged_in.post("/settings/categories/add", data={"name": "Café fund", "parent_id": "", "kind": "expense"})
    _, c = _ids()
    assert "Café fund" in c
    r = logged_in.post(f"/settings/categories/{c['Café fund']}/rename", data={"name": "Shimla café"})
    assert r.status_code == 200, r.text[:300]
    _, c = _ids()
    logged_in.post(f"/settings/categories/{c['Shimla café']}/toggle")
    with session_scope() as s:
        cat = s.scalar(select(Category).where(Category.name == "Shimla café"))
        assert cat.is_hidden


def test_month_totals_on_today(logged_in):
    owner_accounts()
    a, c = _ids()
    from datetime import date

    today = date.today().isoformat()
    for kind, amount, cat in (("income", "50000", "Salary"), ("expense", "12500", "Rent & Housing")):
        r = logged_in.post(
            "/api/v1/txn/0",
            json={
                "txn_type": kind,
                "amount": amount,
                "date": today,
                "account_id": a["SBI savings"],
                f"category_{kind}": c[cat],
                "payment_method": "upi",
            },
        )
        assert r.status_code == 200, r.text
    d = logged_in.get("/api/v1/today").json()
    assert (d["income"], d["spent"], d["kept"]) == (5000000, 1250000, 3750000), {
        k: d[k] for k in ("income", "spend", "spent", "kept")
    }
