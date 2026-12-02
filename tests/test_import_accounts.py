"""Import: add a missing account without leaving the import; a statement from an account you haven't added is
not read into another one."""

from datetime import date

from sqlalchemy import select
from tests.pdfgen import text_pdf
from tests.test_m4_learning import env  # noqa: F401

from pfos.db.models import Account, ImportFile
from pfos.db.session import session_scope
from pfos.services import imports as svc

OTHER_BANK = text_pdf([["HDFC BANK LTD", "Statement of account", "01/09/2026 OPENING BALANCE 10,000.00"]])


def _upload(c, mode, acct_id, name, data):
    with session_scope() as s:
        bid = svc.open_batch(s, mode).id
    r = c.post(f"/import/batch/{bid}/upload/{acct_id}", files=[("files", (name, data, "application/pdf"))])
    return bid, r


def test_add_another_account_from_the_import(env):  # noqa: F811
    c, ids, cats = env
    page = c.get("/import/monthly").text
    assert 'href="/accounts/new?next=/import/monthly"' in page
    form = c.get("/accounts/new?next=/import/monthly").text
    assert 'name="next" value="/import/monthly"' in form
    r = c.post(
        "/accounts/new",
        data={
            "name": "HDFC savings",
            "kind": "bank",
            "opening_balance": "0",
            "opening_date": "2026-06-01",
            "source_parser": "generic_bank",
            "next": "/import/monthly",
        },  # fmt: skip
        follow_redirects=False,
    )
    assert r.status_code == 303 and r.headers["location"].startswith("/import/monthly?msg=HDFC")
    assert "HDFC savings" in c.get("/import/monthly").text
    r = c.post(
        "/accounts/new",
        data={
            "name": "Other",
            "kind": "bank",
            "opening_balance": "0",
            "opening_date": "2026-06-01",
            "next": "https://example.com/",
        },  # fmt: skip
        follow_redirects=False,
    )
    assert r.headers["location"].startswith("/accounts")  # only ever back to an import


def test_a_statement_nothing_recognises_is_left_to_the_accounts_reader(env):  # noqa: F811
    c, ids, cats = env
    bid, r = _upload(c, "monthly", ids["Kotak savings"], "hdfc-sep.pdf", OTHER_BANK)
    assert "Not read" not in r.text  # a first-page test is never enough to refuse a file
    with session_scope() as s:
        f = s.scalar(select(ImportFile).where(ImportFile.original_name == "hdfc-sep.pdf"))
        assert f.status == "stored"
        svc.process_batch(s, f.batch)  # the Kotak reader tries it, can't read it, and says why
        assert f.status == "failed" and f.n_rows == 0 and f.error


def test_another_known_sources_statement_is_not_read_here(env):  # noqa: F811
    from tests.test_m3_parsers import MF

    c, ids, cats = env
    with session_scope() as s:  # no INDmoney mutual funds account to move it to
        s.get(Account, ids["INDmoney Mutual funds"]).is_archived = True
    bid, r = _upload(c, "monthly", ids["Kotak savings"], "mf.pdf", text_pdf(MF))
    assert "Not read: mf.pdf looks like it" in r.text
    with session_scope() as s:
        f = s.scalar(select(ImportFile).where(ImportFile.original_name == "mf.pdf"))
        assert f.status == "failed" and f.account_id == ids["Kotak savings"]
        svc.process_batch(s, f.batch)  # Process does not read it either
        assert f.status == "failed" and f.n_rows == 0 and f.rows_json == "[]"


def test_the_general_reader_takes_any_bank(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        a = Account(
            name="HDFC savings",
            kind="bank",
            source_parser="generic_bank",
            opening_date=date(2026, 6, 1),
        )
        s.add(a)
        s.flush()
        aid = a.id
    _upload(c, "monthly", aid, "hdfc-sep.pdf", OTHER_BANK)
    with session_scope() as s:
        f = s.scalar(select(ImportFile).where(ImportFile.original_name == "hdfc-sep.pdf"))
        assert f.status == "stored"
