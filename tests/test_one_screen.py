"""Long lists come in pages; rules can be searched and added by hand; each platform shows its holdings."""

from datetime import date

from sqlalchemy import select
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos.db.models import Account, Holding, Rule, Transaction
from pfos.db.session import session_scope
from webcheck import said


def test_money_lines_come_in_pages(env, monkeypatch):
    c, ids, _ = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    from pfos.services import ledger_sync
    from pfos.web.routes import api

    with session_scope() as s:
        ledger_sync.rebuild(s)
    code = next(a["id"] for a in c.get("/api/v1/money/accounts").json()["accounts"] if a["name"] == "SBI savings")
    monkeypatch.setattr(api, "PER_PAGE", 2)
    p1 = c.get(f"/api/v1/money/accounts/{code}/lines", params={"page": 1}).json()
    p2 = c.get(f"/api/v1/money/accounts/{code}/lines", params={"page": 2}).json()
    assert len(p1["lines"]) == 2 and len(p2["lines"]) == 2 and p1["pages"] >= 3
    assert p1["lines"][0]["date"] >= p1["lines"][1]["date"] >= p2["lines"][0]["date"]  # newest first
    last = c.get(f"/api/v1/money/accounts/{code}/lines", params={"page": 999}).json()
    assert last["page"] == last["pages"]  # past the end: the last page


def test_rules_search_pages_and_add_by_hand(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    r = c.post(
        "/settings/rules/add", data={"payee": "Acme  Tech", "direction": "in", "value": f"income|{cats['Salary']}"}
    )
    assert "Rule saved for Acme Tech" in said(r) and "past line" in said(r)
    with session_scope() as s:
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == "ACMETECH", Rule.direction == "in"))
        assert rule and rule.category_id == cats["Salary"]
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH"))
        assert t.category_id == cats["Salary"]
    found = c.get("/api/v1/rules", params={"q": "acme"}).json()
    assert [x["counterparty_name"] for x in found["rules"]] == ["Acme Tech"] and found["matching"] == 1
    assert c.get("/api/v1/rules", params={"q": "zzzz"}).json()["matching"] == 0
    bad = c.post("/settings/rules/add", data={"payee": " ", "direction": "out", "value": ""})
    assert "Write the payee" in said(bad)


def test_investments_show_each_platform(env):
    c, _, _ = env
    with session_scope() as s:
        a = Account(name="Demo broker", kind="investment", opening_date=date(2026, 1, 1))
        s.add(a)
        s.flush()
        s.add(Holding(account_id=a.id, identifier="X1", name="Invented Steel", quantity="3", invested_paise=500_00,
                      current_paise=600_00, as_of=date(2026, 11, 1)))  # fmt: skip
    items = c.get("/api/v1/investments").json()["items"]
    mine = next(i for i in items if i["account"]["name"] == "Demo broker")
    assert "Invented Steel" in str(mine)
