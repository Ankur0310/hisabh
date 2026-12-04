"""M5 (transfers, investments, lending), M6 (recurring, budgets, goals), M7 (reports, export, backup)."""

import csv
import io
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from pfos.db.models import Account, Category, Goal, Transaction
from pfos.db.session import session_scope
from pfos.domain import calculations as calc
from pfos.services import accounts as acct_svc
from pfos.services import budgets as budget_svc
from pfos.services import goals as goal_svc
from pfos.services import investments as inv_svc
from pfos.services import recurring as rec_svc
from pfos.services import reports as rep_svc
from pfos.services import transfers as tr_svc
from webcheck import said


@pytest.fixture
def env(logged_in):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 4, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
        cats = {c.name: c.id for c in s.scalars(select(Category))}
    return logged_in, ids, cats


def add(s, acct, d, amt, direction, narr, txn_type="unclassified", cat=None, key=None, kind=""):
    t = Transaction(
        account_id=acct,
        date=d,
        amount_paise=amt,
        direction=direction,
        raw_narration=narr,
        txn_type=txn_type,
        category_id=cat,
        import_id=1,
        review_status="needs_review",
        tag_source="none",
        counterparty_key=key,
        counterparty_kind=kind,
        counterparty_name=key or "",
    )
    s.add(t)
    s.flush()
    return t


# ---------------- M5
def test_transfers_auto_and_suggested(env):
    c, ids, _ = env
    with session_scope() as s:
        a = add(s, ids["SBI savings"], date(2026, 10, 10), 10000_00, "out", "IMPS/1/ASHAVERMA/IDFB/x", "transfer")
        b = add(
            s, ids["IDFC First savings"], date(2026, 10, 10), 10000_00, "in", "IMPS/622/ASHAVERMA/SBIN0000001/0048/"
        )
        p = add(
            s,
            ids["IDFC First savings"],
            date(2026, 10, 22),
            3000_00,
            "out",
            "UPI/DR/1/SBM Bank/AIRP/sbmbank/Pay via Razorpay",
            "transfer",
        )
        q = add(s, ids["SBM ZET card"], date(2026, 10, 22), 3000_00, "in", "Bill Payment/Bill Due", "transfer")
        x = add(s, ids["Kotak savings"], date(2026, 10, 5), 500_00, "out", "UPI/RANDOM/KKBK/1/UPI")
        y = add(s, ids["SBI savings"], date(2026, 10, 6), 500_00, "in", "UPI/CR/2/SOMEONE/SBIN/3/UPI")
        before = calc.net_worth(acct_svc.list_accounts(s), list(s.scalars(select(Transaction)))).value
        r = tr_svc.auto_link(s)
        assert r == {"linked": 2, "suggested": 1}
        assert a.transfer_group_id == b.transfer_group_id and p.transfer_group_id == q.transfer_group_id
        assert b.txn_type == "transfer" and x.transfer_group_id is None
        after = calc.net_worth(acct_svc.list_accounts(s), list(s.scalars(select(Transaction)))).value
        assert before == after  # linking never changes balances
    assert len(c.get("/api/v1/transfers").json()["maybe"]) == 1
    c.post("/transfers/confirm", data={"pair": f"{x.id}-{y.id}"})
    with session_scope() as s:
        assert s.get(Transaction, x.id).transfer_group_id is not None


def test_us_rupees_from_bank_payments(env):
    c, ids, _ = env
    with session_scope() as s:
        add(
            s,
            ids["SBI savings"],
            date(2026, 10, 1),
            4500_00,
            "out",
            "UPI/DR/1/INDmoney/ICIC/indmoney.s/INDM",
            "investment",
        )
        add(
            s,
            ids["SBI savings"],
            date(2026, 10, 2),
            9000_00,
            "out",
            "UPI/DR/2/INDmoney/ICIC/indstocks./INDM",
            "investment",
        )
    r = c.post("/investments/us", data={"handle": "indmoney.s"})
    assert "US stocks updated" in said(r) and "1 new bank payment" in said(r)
    with session_scope() as s:
        bal = acct_svc.balances(s)
        assert bal[ids["INDmoney US stocks"]] == 4500_00
        assert inv_svc.sync_us(s) == 0  # idempotent
    assert "INDmoney US stocks" in [i["account"]["name"] for i in c.get("/api/v1/investments").json()["items"]]


def test_recurring_detection_and_expected(env):
    c, ids, cats = env
    with session_scope() as s:
        for i, m in enumerate((7, 8, 9, 10)):
            add(
                s,
                ids["SBI savings"],
                date(2026, m, 1),
                150000_00 + i * 100,
                "in",
                "NEFT*HSBC*ACME TECH",
                "income",
                cats["Salary"],
                key="ACMETECH",
            )
        for d in range(0, 35, 7):
            add(
                s,
                ids["SBI savings"],
                date(2026, 10, 1) + timedelta(days=d),
                625_00,
                "out",
                "UPI/DR/1/NEOKRED/ESFB/neokred/UPI",
                "investment",
                key="NEOKRED",
            )
        sugg = rec_svc.detect(s, today=date(2026, 11, 5))
        kinds = {(d["key"], d["frequency"]) for d in sugg}
        assert ("ACMETECH", "monthly") in kinds and ("NEOKRED", "weekly") in kinds
        sal = next(d for d in sugg if d["key"] == "ACMETECH")
    v = f"{sal['key']}|{sal['direction']}|{sal['account_id']}|{sal['txn_type']}|{sal['category_id']}|{sal['amount']}|monthly|1|Salary"
    c.post("/recurring/add", data={"pick": v})
    with session_scope() as s:
        st = rec_svc.status_for_month(s, date(2026, 10, 1), today=date(2026, 10, 15))
        assert st[0]["state"] == "seen"
        nov = rec_svc.status_for_month(s, date(2026, 11, 1), today=date(2026, 10, 15))
        assert nov[0]["state"] == "due"
        # expected items never change totals
        r = calc.income_and_expenses(list(s.scalars(select(Transaction))), date(2026, 11, 1), date(2026, 11, 30))
        assert r["income"] == 0


def test_budgets_include_subcategories_and_ignore_transfers(env):
    c, ids, cats = env
    c.post("/budgets/save", data={f"b_{cats['Food & Dining']}": "1000", "b_all": "5000"})
    with session_scope() as s:
        add(
            s,
            ids["SBI savings"],
            date(2026, 10, 3),
            850_00,
            "out",
            "UPI/DR/1/SWIGGY/x/UPI",
            "expense",
            cats["Food Delivery"],
        )
        add(s, ids["SBI savings"], date(2026, 10, 4), 9999_00, "out", "IMPS/1/ME/x", "transfer")
        p = budget_svc.progress(s, list(s.scalars(select(Transaction))), date(2026, 10, 1), date(2026, 10, 31))
        food = next(r for r in p["rows"] if r["name"] == "Food & Dining")
        assert food["spent"] == 850_00 and food["level"] == "warn"
        overall = next(r for r in p["rows"] if r["name"] == "Overall")
        assert overall["spent"] == 850_00
    assert "Food & Dining" in c.get("/api/v1/budgets", params={"month": "2026-10"}).text


def test_goals_progress(env):
    c, ids, _ = env
    with session_scope() as s:
        s.get(Account, ids["SBI savings"]).opening_balance_paise = 200000_00
    today = date.today()
    target = date(today.year + 2, today.month, 1)
    c.post(
        "/goals/save",
        data={
            "name": "Shimla café",
            "target": "1000000",
            "target_date": target.isoformat(),
            "manual": "100000",
            "accounts": [str(ids["SBI savings"])],
        },
    )
    with session_scope() as s:
        g = s.scalar(select(Goal))
        p = goal_svc.progress(g, acct_svc.balances(s), today)
        assert p["saved"] == 300000_00 and p["months"] == 24 and p["monthly"] == (1000000_00 - 300000_00) // 24
    assert "Shimla café" in c.get("/api/v1/goals").text


# ---------------- M7
def test_reports_and_networth_history(env):
    c, ids, cats = env
    with session_scope() as s:
        add(s, ids["SBI savings"], date(2026, 9, 1), 100000_00, "in", "NEFT*SAL", "income", cats["Salary"])
        add(s, ids["SBI savings"], date(2026, 9, 5), 25000_00, "out", "RENT", "expense", cats["Rent & Housing"])
        add(s, ids["SBI savings"], date(2026, 10, 5), 30000_00, "out", "RENT", "expense", cats["Rent & Housing"])
        txns = list(s.scalars(select(Transaction)))
        m = rep_svc.monthly(s, txns, 2026, 10)
        rent = next(r for r in m["rows"] if r["name"] == "Rent & Housing")
        assert rent["now"] == 30000_00 and rent["before"] == 25000_00
        y = rep_svc.yearly(txns, 2026)
        assert y[5]["label"] == "Sep 26" and y[5]["savings"] == 75000_00 and len(y) == 12
        h = rep_svc.networth_history(acct_svc.list_accounts(s), txns, 3, today=date(2026, 10, 31))
        assert [x["value"] for x in h] == [0, 75000_00, 45000_00]
    for v in ("monthly&month=2026-10", "yearly&fy=2026", f"category&cat={cats['Rent & Housing']}", "networth"):
        r = c.get(f"/api/v1/reports?view={v}")
        assert r.status_code == 200, v


def test_export_csv_matches_report(env):
    c, ids, cats = env
    with session_scope() as s:
        add(s, ids["SBI savings"], date(2026, 10, 5), 30000_00, "out", "RENT, Oct", "expense", cats["Rent & Housing"])
    r = c.get("/transactions/export.csv?start=2026-10-01&end=2026-10-31")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 1 and rows[0]["amount"] == "30000.00" and rows[0]["statement_text"] == "RENT, Oct"


def test_backup_and_restore(env):
    c, ids, cats = env
    c.post("/settings/backup")
    with session_scope() as s:
        add(s, ids["SBI savings"], date(2026, 10, 5), 100_00, "out", "AFTER BACKUP", "expense", cats["Miscellaneous"])
    from pfos.services import backup

    name = backup.list_backups()[0].name
    assert "Type RESTORE" in said(c.post("/settings/restore", data={"name": name, "confirm": "no"}))
    r = c.post("/settings/restore", data={"name": name, "confirm": "RESTORE"})
    assert "Restored" in said(r)
    with session_scope() as s:
        assert s.scalar(select(Transaction).where(Transaction.raw_narration == "AFTER BACKUP")) is None
    mine = [b for b in backup.list_backups() if "before-building-the-ledger" not in b.name]  # not the ledger's own
    assert len(mine) == 2  # safety backup made before restore


def test_every_screen_answers(env):
    c, ids, _ = env
    for p in ("me", "today", "inbox", "money/accounts", "transactions", "transfers", "people", "investments",
              "budgets", "goals", "plan", "reports", "insights", "settings", "rules", "categories/all", "imports",
              "phone", "ai", "feedback", "accounts/manage"):  # fmt: skip
        assert c.get(f"/api/v1/{p}").status_code == 200, p
