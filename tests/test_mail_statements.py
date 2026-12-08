"""Statements from Gmail: emailed statements go to the right account by themselves, once, and can be undone.
A fake mailbox stands in for Gmail; every person, card and email here is invented."""

import sys
from email.message import EmailMessage
from pathlib import Path

import pytest
from sqlalchemy import func, select

from pdfgen import text_pdf
from pfos import settings_store
from pfos.db.models import Account, SavedPassword, Transaction
from pfos.db.session import session_scope
from pfos.mail import auto, gmail
from pfos.services import imports as svc
from pfos.services import onboarding as ob
from pfos.services import vault

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "demo"))
make_statements = pytest.importorskip("make_statements")

ADDRESS = "riya.kapoor.demo@gmail.com"
APP_PASSWORD = "abcd efgh ijkl mnop"


class FakeMailbox:
    """Holds emails in memory; counts downloads so a second check can be seen skipping what it handled."""

    def __init__(self, messages: list[bytes]):
        self.messages = messages
        self.fetched = 0

    def search(self, since):
        return [str(i + 1) for i in range(len(self.messages))]

    def size(self, uid):
        return len(self.messages[int(uid) - 1])

    def headers(self, uids):
        return {u: (len(self.messages[int(u) - 1]), self.messages[int(u) - 1].split(b"\n\n")[0]) for u in uids}

    def fetch(self, uid):
        self.fetched += 1
        return self.messages[int(uid) - 1]

    def close(self):
        pass


def mail(sender: str, subject: str, files: list[tuple[str, bytes]], msg_id: str) -> bytes:
    m = EmailMessage()
    m["From"] = sender
    m["To"] = ADDRESS
    m["Subject"] = subject
    m["Date"] = "Mon, 02 Nov 2026 09:00:00 +0530"
    m["Message-ID"] = f"<{msg_id}@mail.example>"
    m.set_content("Please find your statement attached.")
    for name, data in files:
        m.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return m.as_bytes()


@pytest.fixture
def riya(client, tmp_path, monkeypatch):
    """Riya (invented) has imported her bank statement and September's card statements."""
    stm = tmp_path / "statements"
    make_statements.main(stm)
    client.post("/setup", data={"name": "Riya Kapoor", "pin": "4321", "confirm": "4321"})
    settings_store.set("onboarding", "finished")
    with session_scope() as s:
        ob.create_accounts(s, ["hdfc", "hdfccard", "icicicard", "axiscard"])
        ids = {a.name: a.id for a in s.scalars(select(Account))}
        bid = svc.open_batch(s, "initial").id
    files = {
        "HDFC savings": ["HDFC savings Sep-Nov 2026.pdf"],
        "HDFC credit card": ["HDFC Millennia card Sep 2026.pdf"],
        "ICICI credit card": ["ICICI Amazon Pay card Sep 2026.pdf"],
        "Axis credit card": ["Axis Flipkart card Sep 2026.pdf"],
    }
    for acct, names in files.items():
        client.post(
            f"/import/batch/{bid}/upload/{ids[acct]}",
            files=[("files", (n, (stm / n).read_bytes(), "application/pdf")) for n in names],
        )
    client.post(f"/import/batch/{bid}/process")
    client.post(f"/import/batch/{bid}/commit")
    return client, stm, ids


def rows(account_id: int) -> int:
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(Transaction).where(Transaction.account_id == account_id))


def use(monkeypatch, box: FakeMailbox, password: str = APP_PASSWORD.replace(" ", "")):
    def open_mailbox(address, pw):
        if address != ADDRESS or pw != password:
            raise gmail.LoginFailed("[AUTHENTICATIONFAILED] Invalid credentials")
        return box

    monkeypatch.setattr(gmail, "open_mailbox", open_mailbox)


def test_wrong_password_is_explained_and_nothing_saved(riya, monkeypatch):
    use(monkeypatch, FakeMailbox([]))
    with pytest.raises(ValueError, match="app password"):
        auto.connect(ADDRESS, "wxyz wxyz wxyz wxyz")
    assert not auto.state()["connected"]
    with pytest.raises(ValueError, match="Gmail address"):
        auto.connect("riya", APP_PASSWORD)


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
def test_emailed_statements_go_to_their_accounts_once(riya, monkeypatch):
    client, stm, ids = riya
    invoice = text_pdf([["TAX INVOICE", "Order 4471 for one pair of shoes", "Total Rs. 1,299"]])
    box = FakeMailbox(
        [
            mail("HDFC Bank <alerts@hdfcbank.example>", "Your Millennia card statement for October",
                 [("Statement_Oct.pdf", (stm / "HDFC Millennia card Oct 2026.pdf").read_bytes())], "a1"),
            mail("Shoe shop <orders@shoes.example>", "Your order", [("invoice.pdf", invoice)], "a2"),
            mail("ICICI Bank <cards@icicibank.example>", "Amazon Pay card e-statement",
                 [("estatement.pdf", (stm / "ICICI Amazon Pay card Oct 2026.pdf").read_bytes())], "a3"),
            mail("HDFC Bank <alerts@hdfcbank.example>", "Your Millennia card statement for September",
                 [("Statement_Sep.pdf", (stm / "HDFC Millennia card Sep 2026.pdf").read_bytes())], "a4"),
        ]
    )  # fmt: skip
    use(monkeypatch, box)
    before = {k: rows(v) for k, v in ids.items()}
    auto.connect(ADDRESS, APP_PASSWORD)
    with session_scope() as s:  # the app password is kept encrypted, never as typed
        assert "abcd" not in auto._get(s, auto.SECRET)

    r = auto.check()
    assert (r.imported, r.already, r.waiting, r.error) == (2, 1, 0, "")
    assert rows(ids["HDFC credit card"]) > before["HDFC credit card"]
    assert rows(ids["ICICI credit card"]) > before["ICICI credit card"]
    assert rows(ids["Axis credit card"]) == before["Axis credit card"]
    assert rows(ids["HDFC savings"]) == before["HDFC savings"]

    st = client.get("/api/v1/mail").json()
    assert st["connected"] and st["address"] == ADDRESS and "password" not in str(st).lower().replace("app ", "")
    by_file = {e["file"]: e for e in st["log"]}
    assert by_file["Statement_Oct.pdf"]["account"] == "HDFC credit card"
    assert by_file["Statement_Oct.pdf"]["status"] == "imported" and by_file["Statement_Oct.pdf"]["added"] > 0
    assert by_file["Statement_Sep.pdf"]["status"] == "already"
    assert "invoice.pdf" not in by_file  # not a statement: skipped quietly

    downloads = box.fetched
    again = auto.check()
    assert (again.imported, again.emails) == (0, 0)
    assert box.fetched == downloads  # only the headers were looked at again: every email was handled
    assert rows(ids["HDFC credit card"]) > before["HDFC credit card"]

    # undo one statement from the list
    batch = by_file["estatement.pdf"]["batch"]
    res = client.post(f"/api/v1/mail/undo/{batch}").json()
    assert res["removed"] > 0
    assert rows(ids["ICICI credit card"]) == before["ICICI credit card"]
    assert next(e for e in res["log"] if e["file"] == "estatement.pdf")["undone"]


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
def test_locked_statement_waits_for_a_saved_password(riya, monkeypatch):
    client, stm, ids = riya
    lines = make_statements.card_statement("Axis Flipkart card", 2026, 10)
    locked = text_pdf([lines], password="RIYA0101", font_size=7)
    box = FakeMailbox([mail("Axis Bank <cards@axisbank.example>", "Flipkart card statement",
                            [("AxisStatement.pdf", locked)], "b1")])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    before = rows(ids["Axis credit card"])

    r = auto.check()
    assert (r.imported, r.waiting) == (0, 1)
    assert auto.state()["log"][0]["status"] == "password"

    with session_scope() as s:  # Riya saves the password once (Import, “Remember”)
        s.add(SavedPassword(account_id=ids["Axis credit card"], ciphertext=vault.encrypt("RIYA0101")))
    r = auto.check()
    assert r.imported == 1
    assert rows(ids["Axis credit card"]) > before
    assert [e["status"] for e in auto.state()["log"]] == ["imported"]  # its waiting line was replaced


def test_statement_for_a_new_account_waits(riya, monkeypatch):
    client, stm, ids = riya
    lines = ["KOTAK MAHINDRA BANK CREDIT CARD", "Card number XXXX XXXX XXXX 6602", "Statement period 01/10/2026",
             "Total amount due Rs. 4,200.00"]  # fmt: skip
    box = FakeMailbox([mail("Kotak <cards@kotak.example>", "Card statement", [("kotak.pdf", text_pdf([lines]))], "c1")])
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert (r.imported, r.waiting) == (0, 1)
    assert auto.state()["log"][0]["status"] == "no_account"


def test_checks_wait_while_locked_and_pin_change_keeps_it_working(riya, monkeypatch):
    client, stm, ids = riya
    box = FakeMailbox([])
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    vault.lock()
    assert auto.check().error == "locked"
    assert not auto._due()
    vault.unlock("4321")
    r = client.post("/settings/pin", data={"current": "4321", "pin": "9876", "confirm": "9876"})
    assert r.status_code in (200, 303)
    vault.lock()
    vault.unlock("9876")
    assert auto.check().error == ""


def test_disconnect_forgets_the_password_and_phone_cannot_connect(riya, monkeypatch):
    client, *_ = riya
    use(monkeypatch, FakeMailbox([]))
    r = client.post("/api/v1/mail/connect", json={"address": ADDRESS, "password": APP_PASSWORD})
    assert r.status_code == 200 and r.json()["connected"]
    st = client.post("/api/v1/mail/disconnect").json()
    assert not st["connected"]
    with session_scope() as s:
        assert auto._get(s, auto.SECRET) == ""
    from pfos import config

    monkeypatch.setattr(config, "DEVICE", "phone")
    r = client.post("/api/v1/mail/connect", json={"address": ADDRESS, "password": APP_PASSWORD})
    assert r.status_code == 400


def test_a_check_that_breaks_says_so(riya, monkeypatch):
    class Broken(FakeMailbox):
        def search(self, since):
            raise OSError("connection reset")

    use(monkeypatch, Broken([]))
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    st = auto.state()
    assert "connection reset" in r.error and "connection reset" in st["error"]
    assert st["lastCheck"] and not st["checking"] and st["progress"]["step"] == ""


def test_a_timed_out_download_signs_in_again(riya, monkeypatch):
    client, stm, ids = riya

    class Flaky(FakeMailbox):
        broken = True

        def fetch(self, uid):
            if self.broken:
                self.broken = False
                raise TimeoutError("The read operation timed out")
            return super().fetch(uid)

    box = Flaky([mail("HDFC Bank <alerts@hdfcbank.example>", "Millennia card statement",
                      [("Statement_Oct.pdf", (stm / "HDFC Millennia card Oct 2026.pdf").read_bytes())], "d1")])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert (r.imported, r.error) == (1, "")


def test_gmail_that_stops_answering_is_reported(riya, monkeypatch):
    class Dead(FakeMailbox):
        def fetch(self, uid):
            raise TimeoutError("cannot read from timed out object")

    msgs = [mail("Bank <a@bank.example>", "Statement", [("s.pdf", b"%PDF-1.4")], f"e{i}") for i in range(5)]
    use(monkeypatch, Dead(msgs))
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert "stopped answering after 3 of 5" in r.error
    assert "stopped answering" in auto.state()["error"]


@pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")
def test_a_dropped_import_leaves_nothing_behind(riya, tmp_path):
    from pfos.db.models import ImportBatch, ImportFile

    client, stm, ids = riya
    copy = tmp_path / "copy.pdf"
    copy.write_bytes(b"x")
    with session_scope() as s:
        b = ImportBatch(mode="monthly", status="collecting")
        s.add(b)
        s.flush()
        s.add(
            ImportFile(
                batch=b,
                account_id=ids["HDFC savings"],
                original_name="x.pdf",
                stored_path=str(copy),
                file_hash="0" * 64,
            )
        )
        s.flush()
        bid = b.id
        auto._drop(s, b)
    with session_scope() as s:
        assert s.get(ImportBatch, bid) is None
        assert not s.scalars(select(ImportFile).where(ImportFile.batch_id == bid)).all()
    assert not copy.exists()


def test_locked_trading_and_exchange_emails_are_not_listed(riya, monkeypatch):
    locked = text_pdf([["Some locked report", "Client code ZZ0001"]], password="ZZ0001")
    box = FakeMailbox(
        [
            mail("INDmoney <statements@transactions.indmoney.example>", "Daily Margin Statement from INDmoney",
                 [("GMG_ZZ0001.PDF", locked)], "f1"),
            mail("INDmoney <statements@transactions.indmoney.example>", "Contract Note for trades on 08/11/2026",
                 [("CN_ZZ0001.PDF", locked)], "f2"),
            mail("NSE <nse_alerts@nse.co.in>", "Funds/Securities Balance", [("ZZ0001_1.pdf", locked)], "f3"),
            mail("Shop <orders@shop.example>", "Your monthly statement", [("locked.pdf", locked)], "f4"),
        ]
    )  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    with session_scope() as s:  # a line left by the first version, for one of these emails
        auto._put(s, auto.LOG, '[{"file": "CN_ZZ0001.PDF", "subject": "Contract Note for trades on 08/11/2026", '
                               '"status": "password"}]')  # fmt: skip
    r = auto.check()
    assert (r.waiting, r.imported) == (0, 0)
    assert auto.state()["log"] == []
    downloads = box.fetched
    auto.check()
    assert box.fetched == downloads  # handled: not downloaded again
