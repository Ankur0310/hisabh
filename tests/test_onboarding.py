"""A new person, start to finish: profile -> accounts -> statements -> reading -> people -> statement."""

from sqlalchemy import select
from tests.test_m2_import import SEP, csv_statement

from pfos.db.ledger_tables import RelationRow
from pfos.db.models import Account, Rule, Transaction
from pfos.db.session import session_scope
from pfos.services import imports as svc


def test_new_person_walks_the_whole_journey(client):
    r = client.post("/setup", data={"name": "Neha Sharma", "pin": "4321", "confirm": "4321"}, follow_redirects=False)
    assert r.headers["location"] == "/welcome/accounts"
    assert client.get("/", follow_redirects=False).headers["location"] == "/welcome"  # Today waits for onboarding

    page = client.get("/welcome/accounts")
    assert page.status_code == 200 and "Where is your money?" in page.text
    assert (
        "reads its PDF" in page.text and "PDF, CSV or Excel" in page.text and "Any other account, anywhere" in page.text
    )
    r = client.post(
        "/welcome/accounts",
        data={
            "pick": ["sbi", "mf"],
            "o_name_0": "UCO savings",
            "o_kind_0": "bank",
            "o_cur_0": "INR",
            "o_how_0": "statements",
            "o_name_1": "TD chequing",
            "o_kind_1": "bank",
            "o_cur_1": "CAD",
            "o_how_1": "typed",
            "o_value_1": "2,500.00",
            "o_date_1": "2026-11-01",
            "rate_CAD": "61.20",
        },
    )
    assert r.status_code == 200 and "Add your statements" in r.text and "Added 4 accounts" in r.text
    with session_scope() as s:
        accts = {a.name: a for a in s.scalars(select(Account))}
        assert set(accts) == {"SBI savings", "Mutual funds", "UCO savings", "TD chequing"}
        assert accts["UCO savings"].source_parser == "generic_bank"  # any bank: the general reader
        td = accts["TD chequing"]
        assert (td.currency, td.source_parser, td.opening_balance_paise) == ("CAD", "manual", 2500_00)
        assert accts["SBI savings"].source_parser == "sbi_bank" and accts["Mutual funds"].asset_class == "mutual_funds"
        sbi = accts["SBI savings"].id
        bid = svc.open_batch(s, "initial").id

    r = client.post(
        f"/import/batch/{bid}/upload/{sbi}", files=[("files", ("sep.csv", csv_statement(SEP, 50000.0), "text/csv"))]
    )
    assert r.url.path == "/welcome/statements"  # the import pages bring you back into onboarding
    r = client.post(f"/import/batch/{bid}/process")
    assert r.url.path == "/welcome/statements" and "Summary" in r.text
    r = client.post(f"/import/batch/{bid}/commit")
    assert r.url.path == "/welcome/read" and "5 transactions read" in r.text

    r = client.post("/welcome/read")
    assert r.url.path == "/welcome/people" and "Who are these people?" in r.text and "Rahul" in r.text.title()
    with session_scope() as s:
        key = s.scalar(select(Transaction.counterparty_key).where(Transaction.raw_narration.like("%RAHUL%")))
    r = client.post("/welcome/people", data={f"rel_{key}": "family", f"name_{key}": "Rahul S", "then": "stay"})
    assert "Saved 1 answer" in r.text
    with session_scope() as s:
        assert s.scalar(select(RelationRow.relation).where(RelationRow.counterparty_key == key)) == "family"
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == key, Rule.direction == "out"))
        assert rule is not None and rule.txn_type == "expense" and rule.category.name == "Family"

    r = client.post("/welcome/people", data={"then": "next"})
    assert r.url.path == "/welcome/done" and "Your statement" in r.text
    assert "4 of 4" in r.text  # every account balance matches its statement, the Canadian one in dollars
    assert "C$2,500.00" in r.text
    assert "Account balances match your statements" in r.text and "Family" in r.text
    r = client.post("/welcome/finish")
    assert r.url.path == "/" and "You have" in r.text and "Hello, Neha Sharma" in r.text


def test_existing_install_is_never_sent_through_onboarding(logged_in):
    assert logged_in.get("/", follow_redirects=False).status_code == 200
