"""Statements from Gmail: emailed statements go to the right account by themselves, once, and can be undone.
A fake mailbox stands in for Gmail; every person, card and email here is invented."""

import json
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


def mail(sender: str, subject: str, files: list[tuple[str, bytes]], msg_id: str, body: str = "") -> bytes:
    m = EmailMessage()
    m["From"] = sender
    m["To"] = ADDRESS
    m["Subject"] = subject
    m["Date"] = "Mon, 02 Nov 2026 09:00:00 +0530"
    m["Message-ID"] = f"<{msg_id}@mail.example>"
    m.set_content(body or "Please find your statement attached.")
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
        assert "abcd" not in auto._get(s, auto.BOXES) and ADDRESS in auto._get(s, auto.BOXES)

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
        assert auto._boxes(s) == []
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


# ------------------------------------------------------------------ locked statements
AXIS_BODY = (
    "Dear Customer, your Flipkart Axis Bank Credit Card statement is attached. The attachment is password "
    "protected. To open it, enter the first four letters of your name in capitals followed by your date of birth "
    "in DDMM format. For help call us."
)


def locked_axis(month: int, password: str) -> bytes:
    return text_pdf([make_statements.card_statement("Axis Flipkart card", 2026, month)], password=password, font_size=7)


def test_your_details_open_locked_statements_and_are_remembered(riya, monkeypatch):
    client, stm, ids = riya
    box = FakeMailbox([mail("Axis Bank <cards@axisbank.example>", "Flipkart card statement",
                            [("Oct.pdf", locked_axis(10, "RIYA0101"))], "g1", AXIS_BODY)])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    before = rows(ids["Axis credit card"])
    assert auto.check().waiting == 1
    line = auto.state()["log"][0]
    assert line["status"] == "password" and "first four letters of your name" in line["hint"]

    r = client.post("/api/v1/mail/details", json={"name": "Riya Kapoor", "dob": "1994-01-01"}).json()
    assert (r["opened"], r["imported"]) == (1, 1)
    assert rows(ids["Axis credit card"]) > before
    assert r["details"]["saved"] and r["details"]["dob"] is True and "1994" not in str(r["details"])
    with session_scope() as s:  # the pattern that worked is saved as a statement password
        assert [vault.decrypt(p.ciphertext) for p in s.scalars(select(SavedPassword))] == ["RIYA0101"]

    box.messages.append(mail("Axis Bank <cards@axisbank.example>", "Flipkart card statement",
                             [("Nov.pdf", locked_axis(11, "RIYA0101"))], "g2", AXIS_BODY))  # fmt: skip
    assert auto.check().imported == 1  # next month: opens by itself


def test_typing_the_password_once_opens_the_others_too(riya, monkeypatch):
    client, stm, ids = riya
    box = FakeMailbox(
        [
            mail("Axis Bank <cards@axisbank.example>", "Flipkart card statement October",
                 [("Oct.pdf", locked_axis(10, "ax!s-7731"))], "h1", AXIS_BODY),
            mail("Axis Bank <cards@axisbank.example>", "Flipkart card statement November",
                 [("Nov.pdf", locked_axis(11, "ax!s-7731"))], "h2", AXIS_BODY),
        ]
    )  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    assert auto.check().waiting == 2
    token = next(e["locked"] for e in auto.state()["log"] if e["file"] == "Oct.pdf")
    bad = client.post("/api/v1/mail/unlock", json={"token": token, "password": "wrong"})
    assert bad.status_code == 400 and "doesn't open" in bad.json()["detail"]
    r = client.post("/api/v1/mail/unlock", json={"token": token, "password": "ax!s-7731"}).json()
    assert (r["opened"], r["imported"]) == (2, 2)
    assert {e["status"] for e in r["log"]} == {"imported"}
    downloads = box.fetched
    auto.check()
    assert box.fetched == downloads  # both emails are done with


def test_import_screen_uses_your_details_too(riya):
    client, stm, ids = riya
    from pfos.services import pw_guess

    with session_scope() as s:
        pw_guess.save(s, pw_guess.clean(name="Riya Kapoor", dob="1994-01-01"))
        b = svc.open_batch(s, "monthly")
        f = svc.add_file(s, b, s.get(Account, ids["Axis credit card"]), "Oct.pdf", locked_axis(10, "riya01011994"))
        assert f.status == "stored"


def test_details_are_checked_and_survive_a_pin_change(riya):
    client, *_ = riya
    from pfos.services import pw_guess

    for bad, why in ((dict(pan="ABC123"), "PAN"), (dict(mobile="12345"), "mobile"), (dict(dob="2999-01-01"), "birth")):
        r = client.post("/api/v1/mail/details", json=bad)
        assert r.status_code == 400 and why in r.json()["detail"]
    client.post("/api/v1/mail/details", json={"pan": "abcde 1234f", "mobile": "+91 98765 43210"})
    client.post("/settings/pin", data={"current": "4321", "pin": "9876", "confirm": "9876"})
    vault.lock()
    vault.unlock("9876")
    with session_scope() as s:
        d = pw_guess.load(s)
        assert (d["pan"], d["mobile"]) == ("ABCDE1234F", "9876543210")
        assert pw_guess.summary(s)["pan"] == "•••••1234F"
    assert "ABCDE1234F" in pw_guess.candidates(d, [])


def unbranded(month: int) -> bytes:
    """An ICICI card statement with the bank's name left out: nothing says which account it's for."""
    lines = make_statements.card_statement("ICICI Amazon Pay card", 2026, month)
    return text_pdf([[x.replace("ICICI BANK ", "") for x in lines]], font_size=7)


def test_your_answer_for_an_unclear_email_is_remembered(riya, monkeypatch):
    client, stm, ids = riya
    box = FakeMailbox([mail("Cards <statements@cards.example>", "Your October 2026 card statement",
                            [("oct.pdf", unbranded(10))], "k1")])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    before = rows(ids["ICICI credit card"])
    assert auto.check().waiting == 1
    line = auto.state()["log"][0]
    assert line["status"] == "no_account" and line["locked"]
    assert "ICICI credit card" in [a["name"] for a in auto.state()["accounts"]]

    r = client.post("/api/v1/mail/assign", json={"token": line["locked"], "account": ids["ICICI credit card"]}).json()
    assert (r["done"], r["imported"]) == (1, 1) and r["rules"] == 1
    assert rows(ids["ICICI credit card"]) > before

    after_oct = rows(ids["ICICI credit card"])
    box.messages.append(mail("Cards <statements@cards.example>", "Your November 2026 card statement",
                             [("nov.pdf", unbranded(11))], "k2"))  # fmt: skip
    assert auto.check().imported == 1  # same sender, same kind of subject: goes in by itself
    assert rows(ids["ICICI credit card"]) > after_oct


def test_skip_emails_like_this(riya, monkeypatch):
    client, stm, ids = riya
    box = FakeMailbox([mail("Cards <statements@cards.example>", "Your October 2026 card statement",
                            [("oct.pdf", unbranded(10))], "m1")])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    auto.check()
    token = auto.state()["log"][0]["locked"]
    r = client.post("/api/v1/mail/assign", json={"token": token, "account": None}).json()
    assert r["log"] == [] and r["done"] == 1
    box.messages.append(mail("Cards <statements@cards.example>", "Your November 2026 card statement",
                             [("nov.pdf", unbranded(11))], "m2"))  # fmt: skip
    again = auto.check()
    assert (again.waiting, again.imported) == (0, 0) and auto.state()["log"] == []
    downloads = box.fetched
    auto.check()
    assert box.fetched == downloads


def test_subject_pattern_ignores_dates_and_numbers():
    assert auto.subject_pattern("Your November 2026 statement for Kotak A/c X0994") == auto.subject_pattern(
        "Your December 2026 statement for Kotak A/c X0994"
    )
    assert auto.is_noise("transactions@transactions.indmoney.example", "Weekly Statement - Funds & Securities", "w.pdf")


def test_receipts_and_trading_notices_are_skipped_and_old_lines_tidied(riya, monkeypatch):
    for sender, subject, name in (
        ("invoice+statements+acct_1x@stripe.com", "Your receipt from Some Labs Inc. #2754", "Invoice-AB12-0001.pdf"),
        ("statements@transactions.indmoney.example", "MTF Position & Funding Statement for 09/09/2026", "MT_1.PDF"),
        ("easiautoreg@cdslindia.co.in", "Mail from CDSL", "DOs_and_DONTs.pdf"),
    ):
        assert auto.is_noise(sender, subject, name), subject
    assert not auto.is_noise(
        "bankstatements@kotak.example", "Your November 2026 statement for Kotak A/c X0994", "54.pdf"
    )

    use(monkeypatch, FakeMailbox([]))
    auto.connect(ADDRESS, APP_PASSWORD)
    old = [
        {"file": "MT_1.PDF", "subject": "MTF Position & Funding Statement for 09/09/2026", "from": "x@indmoney.example",
         "status": "no_account"},
        {"file": "a.pdf", "subject": "Your statement", "from": "x@bank.example", "status": "no_account"},
        {"file": "b.pdf", "subject": "Card statement", "from": "x@bank.example", "status": "imported", "added": 3},
    ]  # fmt: skip
    with session_scope() as s:
        auto._put(s, auto.LOG, json.dumps(old))
    auto.check()
    assert [e["file"] for e in auto.state()["log"]] == ["b.pdf"]


def test_a_fund_house_statement_is_not_taken_for_a_mutual_funds_account():
    mf = Account(name="INDmoney Mutual funds", kind="investment", institution="INDmoney", source_parser="indmoney_mf")
    assert auto._score(mf, "Account Statement - Navi Mutual Fund. Folio 123", "enq@camsonline.example") < 2


def test_older_and_first_statements_go_in_as_history(client, tmp_path, monkeypatch):
    stm = tmp_path / "statements"
    make_statements.main(stm)
    client.post("/setup", data={"name": "Riya Kapoor", "pin": "4321", "confirm": "4321"})
    settings_store.set("onboarding", "finished")
    with session_scope() as s:
        ob.create_accounts(s, ["hdfccard", "icicicard"])
        ids = {a.name: a.id for a in s.scalars(select(Account))}
        bid = svc.open_batch(s, "initial").id
    n = "HDFC Millennia card Oct 2026.pdf"
    client.post(f"/import/batch/{bid}/upload/{ids['HDFC credit card']}",
                files=[("files", (n, (stm / n).read_bytes(), "application/pdf"))])  # fmt: skip
    client.post(f"/import/batch/{bid}/process")
    client.post(f"/import/batch/{bid}/commit")
    oct_rows = rows(ids["HDFC credit card"])
    box = FakeMailbox(
        [
            mail("HDFC Bank <alerts@hdfcbank.example>", "Millennia card statement September",
                 [("Sep.pdf", (stm / "HDFC Millennia card Sep 2026.pdf").read_bytes())], "n1"),
            mail("ICICI Bank <cards@icicibank.example>", "Amazon Pay card statement September",
                 [("isep.pdf", (stm / "ICICI Amazon Pay card Sep 2026.pdf").read_bytes())], "n2"),
            mail("ICICI Bank <cards@icicibank.example>", "Amazon Pay card statement October",
                 [("ioct.pdf", (stm / "ICICI Amazon Pay card Oct 2026.pdf").read_bytes())], "n3"),
        ]
    )  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert (r.imported, r.waiting, r.other) == (3, 0, 0)
    assert rows(ids["HDFC credit card"]) > oct_rows
    assert rows(ids["ICICI credit card"]) > 0  # no history before: its first statements went in too
    assert {e["status"] for e in auto.state()["log"]} == {"imported"}


def test_several_gmail_accounts(riya, monkeypatch):
    client, stm, ids = riya
    other = "riya.work.demo@gmail.com"
    boxes = {
        ADDRESS: FakeMailbox([mail("HDFC Bank <alerts@hdfcbank.example>", "Millennia card statement",
                                   [("hdfc.pdf", (stm / "HDFC Millennia card Oct 2026.pdf").read_bytes())], "p1")]),
        other: FakeMailbox([mail("ICICI Bank <cards@icicibank.example>", "Amazon Pay card statement",
                                 [("icici.pdf", (stm / "ICICI Amazon Pay card Oct 2026.pdf").read_bytes())], "p2")]),
    }  # fmt: skip
    passwords = {ADDRESS: "abcdefghijklmnop", other: "qrstuvwxyzabcdef"}

    def open_mailbox(address, pw):
        if passwords.get(address) != pw:
            raise gmail.LoginFailed("[AUTHENTICATIONFAILED]")
        return boxes[address]

    monkeypatch.setattr(gmail, "open_mailbox", open_mailbox)
    monkeypatch.setattr(auto, "check_soon", lambda: True)  # the test runs the check itself
    client.post("/api/v1/mail/connect", json={"address": ADDRESS, "password": "abcd efgh ijkl mnop"})
    r = client.post("/api/v1/mail/connect", json={"address": other, "password": "qrst uvwx yzab cdef"}).json()
    assert r["addresses"] == [ADDRESS, other]
    auto.check()
    st = auto.state()
    assert {(e["file"], e["mailbox"], e["status"]) for e in st["log"]} == {
        ("hdfc.pdf", ADDRESS, "imported"),
        ("icici.pdf", other, "imported"),
    }
    # a PIN change keeps both working
    client.post("/settings/pin", data={"current": "4321", "pin": "9876", "confirm": "9876"})
    vault.lock()
    vault.unlock("9876")
    assert auto.check().error == ""
    # remove one; the other stays
    r = client.post("/api/v1/mail/disconnect", json={"address": other}).json()
    assert r["addresses"] == [ADDRESS] and r["connected"]


def test_a_first_version_mailbox_is_kept(riya, monkeypatch):
    use(monkeypatch, FakeMailbox([]))
    with session_scope() as s:
        auto._put(s, auto.ADDRESS, ADDRESS)
        auto._put(s, auto.SECRET, vault.encrypt("abcdefghijklmnop"))
        auto._put(s, auto.ON, "1")
    assert auto.state()["addresses"] == [ADDRESS]
    assert auto.check().error == ""


def test_slow_headers_sign_in_again_and_never_crash(riya, monkeypatch):
    client, stm, ids = riya

    class SlowOnce(FakeMailbox):
        broken = True

        def headers(self, uids):
            if self.broken:
                self.broken = False
                raise TimeoutError("The read operation timed out")
            return super().headers(uids)

    box = SlowOnce([mail("HDFC Bank <alerts@hdfcbank.example>", "Millennia card statement",
                         [("Statement_Oct.pdf", (stm / "HDFC Millennia card Oct 2026.pdf").read_bytes())], "h1")])  # fmt: skip
    use(monkeypatch, box)
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert (r.imported, r.error) == (1, "")


def test_headers_that_never_come_are_reported_not_a_crash(riya, monkeypatch):
    class Dead(FakeMailbox):
        def headers(self, uids):
            raise TimeoutError("The read operation timed out")

    msgs = [mail("Bank <a@bank.example>", "Statement", [("s.pdf", b"%PDF-1.4")], f"x{i}") for i in range(3)]
    use(monkeypatch, Dead(msgs))
    auto.connect(ADDRESS, APP_PASSWORD)
    r = auto.check()
    assert "answering very slowly" in r.error and "Nothing is lost" in auto.state()["error"]


def test_headers_are_asked_for_in_small_parts(riya, monkeypatch):
    asked = []

    class Counting(FakeMailbox):
        def headers(self, uids):
            asked.append(len(uids))
            return super().headers(uids)

    msgs = [mail("Bank <a@bank.example>", "Hello", [], f"y{i}") for i in range(auto.HEADER_CHUNK + 5)]
    use(monkeypatch, Counting(msgs))
    auto.connect(ADDRESS, APP_PASSWORD)
    auto.check()
    assert asked == [auto.HEADER_CHUNK, 5]
