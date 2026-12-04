"""A new person: setup opens the app; accounts and statements go in from there, and the ledger is built from the
first import with no setup steps in between. The account presets and the people rules keep working."""

from datetime import date

from sqlalchemy import select
from tests.test_m2_import import SEP, csv_statement

from pfos import settings_store
from pfos.db.ledger_tables import RelationRow
from pfos.db.models import Account, Rule, Transaction
from pfos.db.session import session_scope
from pfos.services import imports as svc
from pfos.services import ledger_sync
from pfos.services import onboarding as ob
from webcheck import said


def test_setup_opens_the_app_and_the_first_import_builds_the_ledger(client):
    r = client.post("/setup", data={"name": "Neha Sharma", "pin": "4321", "confirm": "4321"}, follow_redirects=False)
    assert r.headers["location"] == "/app"
    assert settings_store.get("onboarding") == "finished"
    assert client.get("/", follow_redirects=False).headers["location"] == "/app"
    assert client.get("/welcome/tour", follow_redirects=False).headers["location"] == "/app"  # old address
    r = client.post(
        "/api/v1/accounts",
        json={"name": "SBI savings", "kind": "bank", "opening_balance": "0", "opening_date": "2026-06-01",
              "source_parser": "sbi_bank"},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    with session_scope() as s:
        sbi = s.scalar(select(Account.id).where(Account.name == "SBI savings"))
        bid = svc.open_batch(s, "initial").id
    client.post(
        f"/import/batch/{bid}/upload/{sbi}", files=[("files", ("sep.csv", csv_statement(SEP, 50000.0), "text/csv"))]
    )
    client.post(f"/import/batch/{bid}/process")
    r = client.post(f"/import/batch/{bid}/commit")
    assert "Imported" in said(r) and r.url.path == "/app/inbox"  # on to the questions
    assert client.get("/api/v1/today").json()["empty"] is False  # the first screen built the ledger
    with session_scope() as s:
        assert ledger_sync.has_ledger(s) and all(p.ok for p in ledger_sync.v0.parity(s))


def test_existing_install_opens_the_app(logged_in):
    assert logged_in.get("/", follow_redirects=False).headers["location"] == "/app"


def test_presets_and_typed_accounts(logged_in):
    with session_scope() as s:
        n = ob.create_accounts(
            s,
            ["sbi", "mf"],
            [
                ob.Other(name="UCO savings", kind="bank", currency="INR", typed=False, value_minor=0, as_of=None),
                ob.Other(name="TD chequing", kind="bank", currency="CAD", typed=True, value_minor=2500_00,
                         as_of=date(2026, 11, 1)),
            ],
        )  # fmt: skip
        assert n == 4
        accts = {a.name: a for a in s.scalars(select(Account))}
        assert set(accts) == {"SBI savings", "Mutual funds", "UCO savings", "TD chequing"}
        assert accts["UCO savings"].source_parser == "generic_bank"  # any bank: the general reader
        td = accts["TD chequing"]
        assert (td.currency, td.source_parser, td.opening_balance_paise) == ("CAD", "manual", 2500_00)
        assert accts["SBI savings"].source_parser == "sbi_bank" and accts["Mutual funds"].asset_class == "mutual_funds"


def test_family_relation_becomes_rules(logged_in):
    with session_scope() as s:
        ob.create_accounts(s, ["sbi"])
        sbi = s.scalar(select(Account.id).where(Account.name == "SBI savings"))
        s.add(Transaction(account_id=sbi, date=date(2026, 9, 6), amount_paise=6000_00, direction="out",
                          txn_type="unclassified", raw_narration="UPI/DR/1/RAHUL S/SBIN/9876543210/UPI",
                          counterparty_key="RAHULS", counterparty_name="Rahul S", import_id=1))  # fmt: skip
        s.flush()
        assert [c["key"] for c in ob.people_candidates(s)] == ["RAHULS"]
        ob.set_relation(s, "RAHULS", "family", "Rahul S")
    with session_scope() as s:
        assert s.scalar(select(RelationRow.relation).where(RelationRow.counterparty_key == "RAHULS")) == "family"
        rule = s.scalar(select(Rule).where(Rule.counterparty_key == "RAHULS", Rule.direction == "out"))
        assert rule is not None and rule.txn_type == "expense" and rule.category.name == "Family"
