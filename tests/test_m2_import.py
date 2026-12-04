"""M2: file opening (incl. passwords), CSV/Excel parsing, validation, initial vs monthly import, dedupe,
password vault, coverage."""

import io
import json
from datetime import date

import openpyxl
import pytest
from sqlalchemy import select

from pfos.db.models import Account, ImportBatch, ImportFile, SavedPassword, Transaction
from pfos.db.session import session_scope
from pfos.importers import files as F
from pfos.importers.base import ParsedRow, fingerprints, parse_date
from pfos.importers.tabular import parse_tabular
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc
from pfos.services import vault
from pfos.tagging.builtin_rules import classify, owner_aliases
from webcheck import said

try:
    import pikepdf
except ImportError:  # the phone build has no PDF unlocking
    pikepdf = None
try:
    import msoffcrypto
except ImportError:
    msoffcrypto = None
needs_pikepdf = pytest.mark.skipif(pikepdf is None, reason="no PDF unlocking in this build (the phone)")
needs_msoffcrypto = pytest.mark.skipif(msoffcrypto is None, reason="no Excel unlocking in this build (the phone)")

HEADER = "Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"


def csv_statement(rows, opening):
    """rows: (dd/mm/yyyy, narration, debit, credit). Builds a bank CSV with running balance."""
    bal, out = opening, [HEADER]
    for d, n, dr, cr in rows:
        bal = round(bal - dr + cr, 2)
        out.append(f"{d},{d},{n},,{dr or ''},{cr or ''},{bal:.2f}\n")
    return "".join(out).encode()


SEP = [
    ("01/09/2026", "UPI/DR/600000000001/SWIGGY/ICIC/upiswiggy/UPI", 250.0, 0),
    ("05/09/2026", "UPI/DR/600000000002/INDmoney/HDFC/indmoneymf/Recu", 10000.0, 0),
    ("10/09/2026", "NEFT*HSBC0400002*HSBCN2749*ACME TECH", 0, 100000.0),
    ("15/09/2026", "UPI/DR/600000000003/RAHUL S/SBIN/rahul@oksbi/UPI", 5000.0, 0),
    ("30/09/2026", "INTEREST CREDIT", 0, 759.0),
]
OCT = [
    ("30/09/2026", "INTEREST CREDIT", 0, 759.0),  # overlap with September
    ("02/10/2026", "UPI/DR/600000000004/ZEPTO/YESB/zeptoonline/UPI", 400.0, 0),
    ("05/10/2026", "UPI/DR/600000000005/SBM Bank/AIRP/sbmbank/Pay via Razorpay", 3000.0, 0),
]


def test_parse_date_formats():
    assert parse_date("05-Oct-2026") == date(2026, 10, 5)
    assert parse_date("05 Oct 2026") == date(2026, 10, 5)
    assert parse_date("2026-10-05 13:10:25") == date(2026, 10, 5)
    assert parse_date("05/10/2026") == date(2026, 10, 5)


def test_csv_parse_and_validate():
    st = parse_tabular("csv", csv_statement(SEP, 50000.0), "sbi_bank")
    assert st.ok, st.errors
    assert len(st.rows) == 5 and st.opening_paise == 50000_00
    assert st.rows[2].direction == "in" and st.rows[0].direction == "out"
    assert st.closing_paise == (50000 - 250 - 10000 + 100000 - 5000 + 759) * 100


def test_csv_running_balance_error_detected():
    bad = csv_statement(SEP, 50000.0).replace(b"39750.00", b"39751.00")
    st = parse_tabular("csv", bad, "sbi_bank")
    assert not st.ok and "running balance" in st.errors[0]


def test_newest_first_export_is_reversed():
    data = csv_statement(SEP, 50000.0).decode().split("\n")
    flipped = (data[0] + "\n" + "\n".join(reversed([l for l in data[1:] if l]))).encode()
    st = parse_tabular("csv", flipped, "sbi_bank")
    assert st.ok and st.rows[0].date == date(2026, 9, 1)


def _xlsx(rows, password=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Statement of account"])
    ws.append([])
    ws.append(["Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
    bal = 1000.0
    for d, n, dr, cr in rows:
        bal = round(bal - dr + cr, 2)
        ws.append([d, n, dr or None, cr or None, bal])
    b = io.BytesIO()
    wb.save(b)
    data = b.getvalue()
    if password:
        from msoffcrypto.format.ooxml import OOXMLFile

        out = io.BytesIO()
        OOXMLFile(io.BytesIO(data)).encrypt(password, out)
        data = out.getvalue()
    return data


def test_xlsx_parse():
    o = F.open_file("s.xlsx", _xlsx(SEP))
    st = parse_tabular(o.kind, o.data, "kotak_bank")
    assert st.ok and len(st.rows) == 5 and st.opening_paise == 1000_00


@needs_msoffcrypto
def test_password_protected_xlsx():
    data = _xlsx(SEP, "secret")
    with pytest.raises(F.PasswordRequired):
        F.open_file("s.xlsx", data)
    with pytest.raises(F.WrongPassword):
        F.open_file("s.xlsx", data, "nope")
    o = F.open_file("s.xlsx", data, "secret")
    assert o.was_encrypted and parse_tabular(o.kind, o.data, "kotak_bank").ok


def _locked_pdf(password):
    p = pikepdf.new()
    p.add_blank_page()
    b = io.BytesIO()
    p.save(b, encryption=pikepdf.Encryption(user=password, owner=password))
    return b.getvalue()


@needs_pikepdf
def test_password_protected_pdf():
    data = _locked_pdf("pw1")
    with pytest.raises(F.PasswordRequired):
        F.open_file("a.pdf", data)
    o = F.open_file("a.pdf", data, "pw1")
    assert o.kind == "pdf" and o.was_encrypted
    with pikepdf.open(io.BytesIO(o.data)) as pdf:
        assert not pdf.is_encrypted


def test_fingerprints_stable_and_distinct_same_day():
    r = ParsedRow(date(2026, 10, 1), 2000, "out", "TEA")
    a = fingerprints(1, [r, r])
    assert a[0] != a[1] and fingerprints(1, [r, r]) == a


def test_rules():
    al = owner_aliases("Asha Verma")
    assert classify("UPI/DR/1/INDmoney/HDFC/indmoneymf/Recu", "out", 1, al).txn_type == "investment"
    assert classify("IMPS/1/ASHAVERMA/SBIN0000001/0048/x", "in", 1, al).txn_type == "transfer"
    assert classify("UPI/DR/1/SBM Bank/AIRP/sbmbank/Pay via Razorpay", "out", 1, al).txn_type == "transfer"
    small = classify("UPI/DR/1/RAMU/YESB/q1/UPI", "out", 2_999_00, al)
    big = classify("UPI/DR/1/RAMU/YESB/q1/UPI", "out", 3_000_00, al)
    assert small.category == "UPI Payment" and small.review_status == "auto_ok" and big.review_status == "needs_review"
    assert classify("NEFT*HSBC*ACME", "in", 1, al).txn_type == "unclassified"
    assert owner_aliases("Asha") == []  # single names are not used (too many false matches)


# ---------------------------------------------------------------- vault
def test_vault_roundtrip_and_rekey(client):
    vault.unlock("1111")
    token = vault.encrypt("statement-pw")
    assert "statement-pw" not in token and vault.decrypt(token) == "statement-pw"
    vault.lock()
    with pytest.raises(RuntimeError):
        vault.decrypt(token)
    with pytest.raises(ValueError):
        vault.unlock("9999")

    class Row:
        ciphertext = token

    r = Row()
    vault.rekey("1111", "2222", [r])
    vault.lock()
    vault.unlock("2222")
    assert vault.decrypt(r.ciphertext) == "statement-pw"


# ---------------------------------------------------------------- pipeline
@pytest.fixture
def setup(logged_in):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
    return logged_in, ids


def _upload(client, mode, account_id, name, data):
    with session_scope() as s:
        b = svc.open_batch(s, mode)
        bid = b.id
    r = client.post(
        f"/import/batch/{bid}/upload/{account_id}", files=[("files", (name, data, "application/octet-stream"))]
    )
    assert r.status_code == 200
    return bid


def test_initial_import_sets_t0_dedupes_and_classifies(setup):
    c, ids = setup
    sbi = ids["SBI savings"]
    bid = _upload(c, "initial", sbi, "sep.csv", csv_statement(SEP, 50000.0))
    sep_close = 50000 - 250 - 10000 + 100000 - 5000 + 759
    _upload(c, "initial", sbi, "oct.csv", csv_statement(OCT, sep_close - 759))
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        b = s.get(ImportBatch, bid)
        sm = json.loads(b.summary_json)["accounts"][str(sbi)]
        assert sm["t0_opening"] == 50000_00 and sm["t0_date"] == "2026-09-01"
        assert sm["new"] == 7 and sm["duplicates"] == 1  # overlapping interest row
    r = c.post(f"/import/batch/{bid}/commit")
    assert "Imported 7 transactions" in said(r)
    with session_scope() as s:
        a = s.get(Account, sbi)
        assert a.opening_balance_paise == 50000_00 and a.opening_date == date(2026, 9, 1)
        txns = list(s.scalars(select(Transaction).where(Transaction.account_id == sbi)))
        types = {
            t.raw_narration.split("/")[3] if t.raw_narration.startswith("UPI") else t.raw_narration[:8]: t.txn_type
            for t in txns
        }
        assert types["INDmoney"] == "investment" and types["SBM Bank"] == "transfer" and types["SWIGGY"] == "expense"
        assert types["INTEREST"] == "income" and types["NEFT*HSB"] == "unclassified"
        rahul = next(t for t in txns if "RAHUL" in t.raw_narration)
        assert rahul.review_status == "needs_review"  # ≥ ₹3,000 to a person
        assert acct_svc.balances(s)[sbi] == (sep_close - 400 - 3000) * 100  # matches closing balance
        cov = svc.coverage(s)[sbi]
        assert cov["from"] == date(2026, 9, 1) and cov["to"] == date(2026, 10, 5)


def test_monthly_import_adds_only_new_and_checks_continuity(setup):
    c, ids = setup
    sbi = ids["SBI savings"]
    bid = _upload(c, "initial", sbi, "sep.csv", csv_statement(SEP, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    sep_close = 50000 - 250 - 10000 + 100000 - 5000 + 759
    mb = _upload(c, "monthly", sbi, "oct.csv", csv_statement(OCT, sep_close - 759))
    c.post(f"/import/batch/{mb}/process")
    with session_scope() as s:
        info = json.loads(s.get(ImportBatch, mb).summary_json)["accounts"][str(sbi)]
        assert info["new"] == 2 and info["duplicates"] == 1 and not info["notes"]
        assert s.get(Account, sbi).opening_balance_paise == 50000_00  # untouched by monthly
    c.post(f"/import/batch/{mb}/commit")
    with session_scope() as s:
        assert acct_svc.balances(s)[sbi] == (sep_close - 400 - 3000) * 100


def test_monthly_continuity_warning_when_a_month_is_missing(setup):
    c, ids = setup
    sbi = ids["SBI savings"]
    bid = _upload(c, "initial", sbi, "sep.csv", csv_statement(SEP, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    nov = [("03/11/2026", "UPI/DR/600000000009/ZEPTO/YESB/z/UPI", 100.0, 0)]
    mb = _upload(c, "monthly", sbi, "nov.csv", csv_statement(nov, 12345.0))
    c.post(f"/import/batch/{mb}/process")
    with session_scope() as s:
        info = json.loads(s.get(ImportBatch, mb).summary_json)["accounts"][str(sbi)]
        assert any("statement may be missing" in n for n in info["notes"])


def test_failed_validation_blocks_commit_unless_forced(setup):
    c, ids = setup
    bad = csv_statement(SEP, 50000.0).replace(b"39750.00", b"39751.00")
    bid = _upload(c, "initial", ids["Kotak savings"], "bad.csv", bad)
    c.post(f"/import/batch/{bid}/process")
    r = c.post(f"/import/batch/{bid}/commit")
    assert "failed checks" in said(r)
    r = c.post(f"/import/batch/{bid}/commit", data={"force": "1"})
    assert "Imported" in said(r)


@needs_pikepdf
def test_password_flow_and_remembered_password_reused(setup):
    c, ids = setup
    kotak = ids["Kotak savings"]
    bid = _upload(c, "initial", kotak, "sep.xlsx", _xlsx(SEP, "kotak123"))
    with session_scope() as s:
        f = s.scalar(select(ImportFile).where(ImportFile.batch_id == bid))
        assert f.status == "needs_password"
        fid = f.id
    r = c.post(f"/import/file/{fid}/password", data={"password": "wrong", "remember": "1"})
    assert "Wrong password" in said(r)
    c.post(f"/import/file/{fid}/password", data={"password": "kotak123", "remember": "1"})
    with session_scope() as s:
        assert s.get(ImportFile, fid).status == "stored"
        saved = list(s.scalars(select(SavedPassword)))
        assert len(saved) == 1 and "kotak123" not in saved[0].ciphertext
    # next month's file with the same password opens without asking
    _upload(c, "initial", kotak, "oct.xlsx", _xlsx(OCT, "kotak123"))
    with session_scope() as s:
        files = list(s.scalars(select(ImportFile).where(ImportFile.batch_id == bid)))
        assert all(f.status == "stored" for f in files)


def test_same_file_twice_rejected(setup):
    c, ids = setup
    data = csv_statement(SEP, 50000.0)
    bid = _upload(c, "initial", ids["SBI savings"], "sep.csv", data)
    r = c.post(f"/import/batch/{bid}/upload/{ids['SBI savings']}", files=[("files", ("copy.csv", data, "text/csv"))])
    assert "already added" in said(r)


def test_undo_restores_previous_state(setup):
    c, ids = setup
    sbi = ids["SBI savings"]
    bid = _upload(c, "initial", sbi, "sep.csv", csv_statement(SEP, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    c.post(f"/import/batch/{bid}/undo")
    with session_scope() as s:
        assert s.scalar(select(Transaction)) is None
        a = s.get(Account, sbi)
        assert a.opening_balance_paise == 0 and a.opening_date == date(2026, 6, 1)


def test_wrong_format_for_source_is_explained_and_kept(setup):
    c, ids = setup
    bid = _upload(c, "initial", ids["CoinDCX"], "orders.csv", b"Transaction ID,Crypto\n1,BTC\n")
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        f = s.scalar(select(ImportFile).where(ImportFile.batch_id == bid))
        assert f.status == "failed" and "PDF report" in f.error


def test_import_endpoints_answer(setup):
    c, ids = setup
    bid = _upload(c, "initial", ids["SBI savings"], "sep.csv", csv_statement(SEP, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    for p in ["/api/v1/imports", "/api/v1/imports/initial", "/api/v1/imports/monthly", "/api/v1/settings"]:
        assert c.get(p).status_code == 200, p
    with session_scope() as s:
        summary = json.loads(s.get(ImportBatch, bid).summary_json)
    assert summary["ready"]


def test_restart_requires_pin_again(setup):
    c, _ = setup
    vault.lock()  # simulates an app restart: key is gone
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"


@needs_pikepdf
def test_change_pin_keeps_saved_passwords(setup):
    c, ids = setup
    kotak = ids["Kotak savings"]
    bid = _upload(c, "initial", kotak, "sep.xlsx", _xlsx(SEP, "kotak123"))
    with session_scope() as s:
        fid = s.scalar(select(ImportFile).where(ImportFile.batch_id == bid)).id
    c.post(f"/import/file/{fid}/password", data={"password": "kotak123", "remember": "1"})
    c.post("/settings/pin", data={"current": "4321", "pin": "8765", "confirm": "8765"})
    c.post("/logout")
    c.post("/login", data={"pin": "8765"})
    _upload(c, "initial", kotak, "oct.xlsx", _xlsx(OCT, "kotak123"))
    with session_scope() as s:
        assert all(f.status == "stored" for f in s.scalars(select(ImportFile)))


def test_start_fresh(setup):
    c, ids = setup
    bid = _upload(c, "initial", ids["SBI savings"], "sep.csv", csv_statement(SEP, 50000.0))
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    assert "Type DELETE" in said(c.post("/settings/start-fresh", data={"confirm": "no"}))
    c.post("/settings/start-fresh", data={"confirm": "DELETE"})
    with session_scope() as s:
        assert s.scalar(select(Transaction)) is None and s.scalar(select(ImportBatch)) is None
        assert len(acct_svc.list_accounts(s)) == 13


def test_without_unlocking_a_locked_pdf_says_unlock_it_first(monkeypatch):
    """The phone build has no pikepdf: an unlocked PDF opens; a locked one gets a message to unlock it first."""
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen import canvas

    monkeypatch.setattr(F, "pikepdf", None)

    def pdf(encrypt=None):
        b = io.BytesIO()
        c = canvas.Canvas(b, encrypt=encrypt)
        c.drawString(72, 720, "Invented statement")
        c.save()
        return b.getvalue()

    assert F.open_file("a.pdf", pdf()).kind == "pdf"
    restricted = pdf(StandardEncryption("", ownerPassword="owner", canPrint=0))  # restrictions only, no password
    assert F.open_file("b.pdf", restricted).was_encrypted
    with pytest.raises(F.CantUnlockHere, match="unlocked copy"):
        F.open_file("c.pdf", pdf(StandardEncryption("pw1", ownerPassword="pw1")))
