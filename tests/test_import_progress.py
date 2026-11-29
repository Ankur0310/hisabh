"""Processing shows each file as it is read: format, rows, period or the problem, and a running count;
then the batch-wide checks run once. Reading one file at a time gives the same result as Process."""

import json
from urllib.parse import unquote

from tests.test_m2_import import OCT, SEP, _upload, csv_statement, setup  # noqa: F401

from pfos.db.models import ImportBatch, ImportFile
from pfos.db.session import session_scope


def test_files_are_read_one_by_one_then_checked(setup):  # noqa: F811
    c, ids = setup
    sbi = ids["SBI savings"]
    bid = _upload(c, "initial", sbi, "sep.csv", csv_statement(SEP, 50000.0))
    sep_close = 50000 - 250 - 10000 + 100000 - 5000 + 759
    _upload(c, "initial", sbi, "oct.csv", csv_statement(OCT, sep_close - 759))
    _upload(c, "initial", sbi, "broken.csv", b"not,a,statement\n1,2,3\n")

    page = c.get("/import/initial").text
    assert "Reading your files" in page and "0 of 3 read" in page and 'class="fmt">CSV</span> 3' in page
    assert "Waiting to be read" in page and 'id="process-form"' in page

    with session_scope() as s:
        fids = [f.id for f in s.get(ImportBatch, bid).files]
    seen = [c.post(f"/import/batch/{bid}/read/{fid}").json() for fid in fids]
    assert [x["format"] for x in seen] == ["CSV", "CSV", "CSV"]
    assert seen[0]["ok"] and seen[0]["rows"] == len(SEP) and seen[0]["period"].startswith("01 Sep 2026")
    assert seen[1]["ok"] and seen[1]["rows"] == len(OCT)
    assert not seen[2]["ok"] and seen[2]["status"] == "failed" and seen[2]["error"]

    nxt = c.post(f"/import/batch/{bid}/check").json()["next"]
    assert nxt.startswith("/import/initial?msg=") and nxt.endswith("#summary")
    assert "Read 3 files" in unquote(nxt) and f"{len(SEP) + len(OCT)} rows" in unquote(nxt)
    with session_scope() as s:
        b = s.get(ImportBatch, bid)
        stepwise = json.loads(b.summary_json)
        assert b.status == "processed"
    page = c.get("/import/initial").text
    assert "3 of 3 read" in page and "Read, with problems" in page

    c.post(f"/import/batch/{bid}/process")  # the one-step Process gives the same summary
    with session_scope() as s:
        assert json.loads(s.get(ImportBatch, bid).summary_json) == stepwise


def test_reading_refuses_a_file_from_another_batch(setup):  # noqa: F811
    c, ids = setup
    bid = _upload(c, "initial", ids["SBI savings"], "sep.csv", csv_statement(SEP, 50000.0))
    with session_scope() as s:
        fid = s.query(ImportFile.id).first()[0]
    assert c.post(f"/import/batch/{bid + 99}/read/{fid}").status_code == 404
    assert c.post(f"/import/batch/{bid + 99}/check").status_code == 404
