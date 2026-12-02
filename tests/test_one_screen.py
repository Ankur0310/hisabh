"""Pages fit one screen: long lists page and scroll in their own box; rules can be searched and added by hand."""

from datetime import date

from sqlalchemy import select
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos.db.models import Account, Holding, Rule, Transaction
from pfos.db.session import session_scope


def test_money_lines_come_in_pages(env):
    c, ids, _ = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    from pfos.services import ledger_sync
    from pfos.web.routes import money

    with session_scope() as s:
        ledger_sync.rebuild(s)

    import re

    acct = re.search(r'href="(/money\?acct=[^"]+)"[^>]*>\s*<span>SBI savings', c.get("/money").text).group(1)
    page = c.get(acct).text
    assert 'class="fit"' in page and "newest first" in page
    old = money.PER_PAGE
    try:
        money.PER_PAGE = 2
        p1, p2 = c.get(acct + "&pg=1").text, c.get(acct + "&pg=2").text
        assert "Lines 1 to 2 of" in p1 and "Lines 3 to 4 of" in p2 and 'rel="next"' in p1
        assert c.get(acct + "&pg=999").status_code == 200  # past the end: the last page
    finally:
        money.PER_PAGE = old


def test_rules_search_pages_and_add_by_hand(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    r = c.post(
        "/settings/rules/add", data={"payee": "Acme  Tech", "direction": "in", "value": f"income|{cats['Salary']}"}
    )
    assert "Rule saved for Acme Tech" in r.text and "past line" in r.text
    with session_scope() as s:
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == "ACMETECH", Rule.direction == "in"))
        assert rule and rule.category_id == cats["Salary"]
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH"))
        assert t.category_id == cats["Salary"]
    page = c.get("/settings/rules?q=acme").text
    assert "Acme Tech" in page and "found" in page
    assert "No rule matches" in c.get("/settings/rules?q=zzzz").text
    bad = c.post("/settings/rules/add", data={"payee": " ", "direction": "out", "value": ""})
    assert "Write the payee" in bad.text


def test_investments_open_one_platform(env):
    c, _, _ = env
    with session_scope() as s:
        a = Account(name="Demo broker", kind="investment", opening_date=date(2026, 1, 1))
        s.add(a)
        s.flush()
        s.add(Holding(account_id=a.id, identifier="X1", name="Invented Steel", quantity="3", invested_paise=500_00,
                      current_paise=600_00, as_of=date(2026, 11, 1)))  # fmt: skip
        aid = a.id
    page = c.get("/investments").text
    assert "Demo broker" in page and "1 holding" in page
    one = c.get(f"/investments?p={aid}").text
    assert "Invented Steel" in one and 'aria-current="true"' in one and 'class="fit"' in one
