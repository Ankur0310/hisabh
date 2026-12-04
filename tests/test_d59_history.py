"""D59: an initial import of an earlier period ADDS history; only files whose whole period is imported again
are replaced. Files wrongly replaced before D59 come back with a one-time fix."""

import json
from datetime import date

import pytest
from sqlalchemy import select
from tests.pdfgen import text_pdf
from tests.test_m2_import import OCT, SEP, csv_statement
from tests.test_m3_parsers import MF

from pfos.db.models import Account, Holding, ImportBatch, ImportFile, Transaction
from pfos.db.session import session_scope
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc
from webcheck import said

MF_MAR = [
    [
        "Holdings report as on 31-03-2026",
        "Summary",
        "Total Invested value    16999.15",
        "Total Current value     17500.00",
        "Fund Name               ISIN          Total Units Invested Value Current Value Folio Number",
        "Navi Nifty 50 Index Fund INF959L01FP2 475.067 7999.60 8105.07 1234567890",
        "ICICI Prudential Banking INF109K013J1 57.454 8999.55 9246.65 43146094",
    ]
]
SEP_CLOSE = 50000 - 250 - 10000 + 100000 - 5000 + 759


@pytest.fixture
def setup(logged_in):
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
    return logged_in, ids


def run(c, items):
    with session_scope() as s:
        bid = svc.open_batch(s, "initial").id
    for acct_id, name, data, ctype in items:
        c.post(f"/import/batch/{bid}/upload/{acct_id}", files=[("files", (name, data, ctype))])
    c.post(f"/import/batch/{bid}/process")
    with session_scope() as s:
        summary = json.loads(s.get(ImportBatch, bid).summary_json)
    r = c.post(f"/import/batch/{bid}/commit")
    assert "Imported" in said(r), said(r)
    return bid, summary


def _bank(ids):
    return ids["SBI savings"]


def test_earlier_period_adds_history_and_moves_t0(setup):
    c, ids = setup
    sbi = _bank(ids)
    run(c, [(sbi, "oct.csv", csv_statement(OCT, SEP_CLOSE - 759), "text/csv")])  # newer first
    _, sm = run(c, [(sbi, "sep.csv", csv_statement(SEP, 50000.0), "text/csv")])  # then the earlier month
    info = sm["accounts"][str(sbi)]
    assert info["t0_opening"] == 50000_00 and info["duplicates"] == 1  # overlapping interest row
    with session_scope() as s:
        a = s.get(Account, sbi)
        assert a.opening_balance_paise == 50000_00 and a.opening_date == date(2026, 9, 1)
        assert s.scalar(select(Transaction).where(Transaction.raw_narration.like("%ZEPTO%"))) is not None
        assert len(list(s.scalars(select(Transaction).where(Transaction.account_id == sbi)))) == 7
        assert acct_svc.balances(s)[sbi] == (SEP_CLOSE - 400 - 3000) * 100
        assert {f.status for f in s.scalars(select(ImportFile))} == {"committed"}


def test_same_period_again_replaces(setup):
    c, ids = setup
    sbi = _bank(ids)
    run(c, [(sbi, "sep.csv", csv_statement(SEP, 50000.0), "text/csv")])
    run(c, [(sbi, "sep-fixed.csv", csv_statement(SEP, 50000.0) + b"\n", "text/csv")])  # a re-download
    with session_scope() as s:
        assert len(list(s.scalars(select(Transaction).where(Transaction.account_id == sbi)))) == 5
        assert sorted(f.status for f in s.scalars(select(ImportFile))) == ["committed", "replaced"]


def test_older_snapshot_keeps_latest_value_and_undo_restores(setup):
    c, ids = setup
    mf = ids["INDmoney Mutual funds"]
    run(c, [(mf, "mf-nov.pdf", text_pdf(MF), "application/pdf")])
    bid, _ = run(c, [(mf, "mf-mar.pdf", text_pdf(MF_MAR), "application/pdf")])
    with session_scope() as s:
        a = s.get(Account, mf)
        assert a.opening_balance_paise == 16999_15 and a.opening_date == date(2026, 3, 31)
        assert acct_svc.balances(s)[mf] == 25998_70  # latest snapshot value
        snap = s.scalar(select(Transaction).where(Transaction.account_id == mf))
        assert snap.amount_paise == 25998_70 - 16999_15 and snap.date == date(2026, 11, 22)
        assert len(list(s.scalars(select(Holding).where(Holding.account_id == mf)))) == 3  # Nov holdings
    c.post(f"/import/batch/{bid}/undo")
    with session_scope() as s:
        assert acct_svc.balances(s)[mf] == 25998_70
        assert s.scalar(select(Transaction).where(Transaction.account_id == mf)) is None


def test_restore_files_replaced_before_d59(setup):
    c, ids = setup
    sbi = _bank(ids)
    run(c, [(sbi, "oct.csv", csv_statement(OCT, SEP_CLOSE - 759), "text/csv")])
    run(c, [(sbi, "sep.csv", csv_statement(SEP, 50000.0), "text/csv")])
    with session_scope() as s:  # simulate the old behaviour: October wrongly replaced
        oct_file = s.scalar(select(ImportFile).where(ImportFile.original_name == "oct.csv"))
        for t in s.scalars(select(Transaction).where(Transaction.import_id == oct_file.id)):
            s.delete(t)
        oct_file.status = "replaced"
    with session_scope() as s:
        assert acct_svc.balances(s)[sbi] == (SEP_CLOSE - 759) * 100  # the overlap row belonged to October
        assert svc.restore_replaced_history(s) == 1
    with session_scope() as s:
        assert acct_svc.balances(s)[sbi] == (SEP_CLOSE - 400 - 3000) * 100
        assert len(list(s.scalars(select(Transaction).where(Transaction.account_id == sbi)))) == 7
        assert svc.restore_replaced_history(s) == 0  # never twice


def test_snapshots_leave_no_coverage_gap(setup):
    c, ids = setup
    mf = ids["INDmoney Mutual funds"]
    run(c, [(mf, "mf-nov.pdf", text_pdf(MF), "application/pdf")])
    run(c, [(mf, "mf-mar.pdf", text_pdf(MF_MAR), "application/pdf")])
    with session_scope() as s:
        cov = svc.coverage(s)[mf]
        assert cov["gaps"] == [] and cov["from"] == date(2026, 3, 31) and cov["to"] == date(2026, 11, 22)


def test_ai_gets_owner_examples(setup, monkeypatch):
    from pfos.tagging import ai, engine

    c, ids = setup
    sbi = ids["SBI savings"]
    shop = ("20/09/2026", "UPI/DR/600000000009/MYSTERY SHOP/YESB/q123456789@ybl/UPI", 999.0, 0)
    run(c, [(sbi, "sep.csv", csv_statement(SEP + [shop], 50000.0), "text/csv")])  # the AI only gets spending
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.raw_narration.like("%SWIGGY%")))
        t.tag_source = "manual"
    seen = {}
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})

    def fake(items, keys, examples=None):
        seen["examples"] = examples
        return []

    monkeypatch.setattr(ai, "classify", fake)
    engine.run_job()
    assert engine.STATUS["state"] == "done", engine.STATUS
    assert any("SWIGGY" in e["text"] and e["key"] for e in seen["examples"])
    assert "owner tagged similar" in ai.build_prompt([], [], seen["examples"])
