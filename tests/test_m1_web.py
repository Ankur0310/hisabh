"""M1 screens work end to end through the web app."""

from sqlalchemy import select

from pfos.db.models import Account, Category, Transaction
from pfos.db.session import session_scope


def _ids():
    with session_scope() as s:
        a = {x.name: x.id for x in s.scalars(select(Account))}
        c = {x.name: x.id for x in s.scalars(select(Category))}
    return a, c


def test_quick_setup_and_pages(logged_in):
    r = logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
    assert r.status_code == 200 and "Created 13 accounts" in r.text
    a, _ = _ids()
    for path in [
        "/",
        "/accounts",
        f"/accounts/{a['SBM ZET card']}",
        f"/accounts/{a['SBM ZET card']}/edit",
        "/accounts/new",
        "/transactions",
        "/transactions/new",
        "/settings/categories",
    ]:
        assert logged_in.get(path).status_code == 200, path


def test_edit_account_opening_balance(logged_in):
    logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
    a, _ = _ids()
    r = logged_in.post(
        f"/accounts/{a['SBI savings']}/edit",
        data={
            "name": "SBI savings",
            "kind": "bank",
            "institution": "SBI",
            "last4": "0048",
            "opening_balance": "1,90,598.90",
            "opening_date": "2026-09-01",
        },
    )
    assert r.status_code == 200 and "₹1,90,598.90" in r.text


def test_last4_must_be_4_digits(logged_in):
    r = logged_in.post(
        "/accounts/new",
        data={
            "name": "X",
            "kind": "bank",
            "last4": "40209800048",
            "opening_balance": "0",
            "opening_date": "2026-06-01",
        },
    )
    assert r.status_code == 400 and "exactly 4" in r.text


def test_add_expense_via_form_and_list(logged_in):
    logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
    a, c = _ids()
    r = logged_in.post(
        "/transactions/new",
        data={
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
    assert r.status_code == 200
    r = logged_in.get("/transactions?start=2026-10-01&end=2026-10-31")
    assert "Swiggy dinner" in r.text and "₹237.00" in r.text
    r = logged_in.get("/transactions?start=2026-10-01&end=2026-10-31&tag=office&q=swiggy")
    assert "Swiggy dinner" in r.text


def test_split_via_form(logged_in):
    logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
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
    r = logged_in.post("/transactions/new", data=data)
    assert r.status_code == 400 and "add up" in r.text
    data["split_amount"] = ["1500", "500"]
    assert logged_in.post("/transactions/new", data=data).status_code == 200
    with session_scope() as s:
        t = s.scalar(select(Transaction))
        assert len(t.splits) == 2 and t.category_id is None


def test_transfer_via_form_shows_one_line(logged_in):
    logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
    a, _ = _ids()
    logged_in.post(
        "/transactions/new",
        data={
            "txn_type": "transfer",
            "amount": "10000",
            "date": "2026-10-10",
            "account_id": a["SBI savings"],
            "to_account_id": a["Kotak savings"],
            "description": "Move to Kotak",
            "payment_method": "imps",
        },
    )
    r = logged_in.get("/transactions?start=2026-10-01&end=2026-10-31")
    assert r.text.count("Move to Kotak") == 1 and "SBI savings → Kotak savings" in r.text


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


def test_overview_shows_month_totals(logged_in):
    logged_in.post("/accounts/quick-setup", data={"opening_date": "2026-06-01"})
    a, c = _ids()
    from datetime import date

    today = date.today().isoformat()
    logged_in.post(
        "/transactions/new",
        data={
            "txn_type": "income",
            "amount": "50000",
            "date": today,
            "account_id": a["SBI savings"],
            "category_income": c["Salary"],
            "payment_method": "neft",
        },
    )
    logged_in.post(
        "/transactions/new",
        data={
            "txn_type": "expense",
            "amount": "12500",
            "date": today,
            "account_id": a["SBI savings"],
            "category_expense": c["Rent & Housing"],
            "payment_method": "upi",
        },
    )
    r = logged_in.get("/")
    assert "₹50,000</span> went" in r.text and "Spent ₹12,500 in all" in r.text and "₹37,500" in r.text
    assert "You kept 75% of income" in r.text
