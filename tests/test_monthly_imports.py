"""After setup, new statements, undone imports and changed rows reach Today, Money and People,
and every answer the owner gave survives the ledger being rebuilt."""

import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select

from pfos.db.ledger_tables import EntryRow, ShareAnswerRow, StatementLineRow, WaitingAnswerRow
from pfos.db.models import Account, Category, ImportBatch, Transaction
from pfos.db.session import session_scope
from pfos.legacy import v0
from pfos.match import waiting
from pfos.services import imports as svc
from pfos.services import ledger_sync

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "demo"))
make_statements = pytest.importorskip("make_statements")

CARDS = ("HDFC Millennia card", "ICICI Amazon Pay card", "Axis Flipkart card")


def _ids() -> dict[str, int]:
    with session_scope() as s:
        return {a.name: a.id for a in s.scalars(select(Account))}


def _import(client, mode: str, files: dict[str, list[Path]]) -> None:
    with session_scope() as s:
        bid = svc.open_batch(s, mode).id
    ids = _ids()
    for acct, paths in files.items():
        client.post(
            f"/import/batch/{bid}/upload/{ids[acct]}",
            files=[("files", (p.name, p.read_bytes(), "application/pdf")) for p in paths],
        )
    client.post(f"/import/batch/{bid}/process")
    client.post(f"/import/batch/{bid}/commit")


def _counts() -> tuple[int, int]:
    """(statement rows, statement lines in the ledger)."""
    with session_scope() as s:
        rows = s.scalar(select(func.count()).select_from(Transaction).where(Transaction.import_id.is_not(None)))
        lines = s.scalar(select(func.count()).select_from(StatementLineRow))
        return rows or 0, lines or 0


@pytest.fixture
def set_up(client, tmp_path):
    """Riya (invented) sets up with the bank statement and Sep + Oct card statements."""
    stm = tmp_path / "statements"
    make_statements.main(stm)
    client.post("/setup", data={"name": "Riya Kapoor", "pin": "4321", "confirm": "4321"})
    client.post("/welcome/tour")
    client.post("/welcome/accounts", data={"pick": ["hdfc", "hdfccard", "icicicard", "axiscard"]})
    files = {"HDFC savings": [stm / "HDFC savings Sep-Nov 2026.pdf"]}
    for card, acct in zip(CARDS, ("HDFC credit card", "ICICI credit card", "Axis credit card"), strict=True):
        files[acct] = [stm / f"{card} {m} 2026.pdf" for m in ("Sep", "Oct")]
    _import(client, "initial", files)
    page = client.post("/welcome/read").text
    data = {"then": "next"}
    for k in re.findall(r'name="rel_([^"]+)" value="family"', page):
        data[f"rel_{k}"] = "family" if "SUNITA" in k else ("work" if "NOBROKER" in k else "friend")
    client.post("/welcome/people", data=data)
    assert "Your statement" in client.get("/welcome/done").text
    client.post("/welcome/finish")
    return client, stm


def test_new_month_reaches_money_and_today(set_up):
    client, stm = set_up
    rows, lines = _counts()
    assert rows == lines and rows > 0
    money = client.get("/money?acct=" + _code("HDFC credit card")).text
    assert "Nov 2026</td>" not in money  # no November card lines yet

    nov = {
        acct: [stm / f"{card} Nov 2026.pdf"]
        for card, acct in zip(CARDS, ("HDFC credit card", "ICICI credit card", "Axis credit card"), strict=True)
    }
    _import(client, "monthly", nov)
    money = client.get("/money?acct=" + _code("HDFC credit card")).text  # the first page after the import
    assert "Nov 2026</td>" in money
    rows2, lines2 = _counts()
    assert rows2 > rows and rows2 == lines2  # every statement row is in the ledger exactly once
    with session_scope() as s:
        assert all(p.ok for p in v0.parity(s)), "every balance still matches its statements"
        assert ledger_sync.ensure_fresh(s) is False  # nothing changed since: no second rebuild

    # undo the monthly import: the November lines leave the ledger again
    with session_scope() as s:
        bid = s.scalar(select(ImportBatch.id).where(ImportBatch.mode == "monthly"))
    client.post(f"/import/batch/{bid}/undo")
    assert "Nov 2026</td>" not in client.get("/money?acct=" + _code("HDFC credit card")).text
    assert _counts() == (rows, lines)


def test_answers_survive_a_rebuild(set_up):
    client, stm = set_up
    inbox = client.get("/inbox?g=share").text  # the "friends paying their share" card
    best = None
    for share in [q for q in re.findall(r"/inbox\?q=([a-z0-9]+)", inbox) if q.startswith("s")]:
        page = client.get(f"/inbox?q={share}").text
        best = re.search(r'value="(bill:\d+)" class="primary" id="yes"', page)
        if best:
            break
    assert best, "a friend's payment with a matching bill"
    entry_id = re.search(r'name="entry_id" value="(\d+)"', page).group(1)
    bill = best.group(1)
    client.post("/people/shares", data={"entry_id": entry_id, "choice": bill, "next": "/inbox"})
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(ShareAnswerRow)) == 1
        groups = waiting.waiting_groups(s)
        one_off = groups[0] if groups else None
        if one_off:  # answer only the first row, without a rule
            waiting.answer(
                s,
                one_off.key,
                one_off.direction,
                "Expenses:Miscellaneous",
                "Misc",
                remember=False,
                entry_ids=one_off.entry_ids[:1],
            )
            assert s.scalar(select(func.count()).select_from(WaitingAnswerRow)) == 1
        before = _ledger_story(s)

    with session_scope() as s:  # anything that changes the statement rows makes the next page rebuild
        swiggy = list(s.scalars(select(Transaction).where(Transaction.raw_narration.like("%SWIGGY%"))))
        assert swiggy
        for t in swiggy:
            t.category_id = s.scalar(select(Category.id).where(Category.name == "Entertainment"))
    client.get("/")
    with session_scope() as s:
        after = _ledger_story(s)
        assert after["answers"] == before["answers"]  # the share answer and the one-off answer were replayed
        assert after["swiggy_to"].startswith("Expenses:Entertainment")


def test_a_database_without_a_ledger_is_left_alone(logged_in):
    with session_scope() as s:
        assert ledger_sync.ensure_fresh(s) is False
        assert not s.scalar(select(func.count()).select_from(EntryRow))


def _code(name: str) -> str:
    from urllib.parse import quote

    from pfos.views import ledger_view as lv

    with session_scope() as s:
        return quote(next(a.code for a in lv.my_accounts(s) if a.name == name))


def _ledger_story(s) -> dict:
    """What the owner would see change if an answer were lost."""
    live = ledger_sync.v0.store.live_entry_ids(s)
    answers = sorted(
        (e.description, e.date.isoformat())
        for e in s.scalars(select(EntryRow).where(EntryRow.source == "answer"))
        if e.id in live
    )
    from pfos.db.ledger_tables import LedgerAccountRow, PostingRow

    swiggy = s.execute(
        select(LedgerAccountRow.code)
        .join(PostingRow, PostingRow.account_id == LedgerAccountRow.id)
        .join(EntryRow, EntryRow.id == PostingRow.entry_id)
        .where(EntryRow.description.like("%SWIGGY%"), LedgerAccountRow.code.like("Expenses:%"))
        .order_by(EntryRow.id.desc())
    ).scalar()
    return {"answers": answers, "swiggy_to": swiggy or ""}


def test_an_install_from_before_the_ledger_gets_it_built_once(logged_in):
    """An upgraded older install (no 'onboarding' setting, statement rows, no ledger) is built on its own."""
    from datetime import date

    from tests.test_m4_learning import imp, statement

    from pfos.db.models import Setting
    from pfos.services import accounts as acct_svc

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings")).id
    rows = [("03/09/2026", "UPI/DR/600000000901/RAMESH NAIR/ICIC/9876500000@okicici/UPI", 5000.0, 0)]
    imp(logged_in, "initial", sbi, "old.csv", statement(rows)[0])
    with session_scope() as s:  # as an old install left it: a loan to a friend, and no ledger
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "RAMESHNAIR"))
        t.txn_type, t.category_id = "lent", None
        for table in ledger_sync.DERIVED:
            s.execute(delete(table))
        s.delete(s.get(Setting, "onboarding"))
        s.query(Setting).filter(Setting.key == ledger_sync.KEY).delete()
    with session_scope() as s:
        assert not ledger_sync.has_ledger(s)
    assert logged_in.get("/people").status_code == 200  # any page brings the ledger up to date
    with session_scope() as s:
        assert ledger_sync.has_ledger(s) and ledger_sync.ensure_fresh(s) is False
    assert "Ramesh Nair" in logged_in.get("/people").text


def test_setup_in_progress_is_left_alone(logged_in):
    from datetime import date

    from pfos import settings_store
    from pfos.db.models import Account, Transaction
    from pfos.services import ledger_sync

    settings_store.set("onboarding", "statements")  # a new person, mid-setup: setup builds it at its end
    with session_scope() as s:
        a = Account(name="New bank", kind="bank", source_parser="generic_bank", opening_date=date(2026, 1, 1))
        s.add(a)
        s.flush()
        s.add(Transaction(account_id=a.id, date=date(2026, 2, 3), amount_paise=500_00, direction="out",
                          txn_type="expense", raw_narration="X", import_id=1))  # fmt: skip
    with session_scope() as s:
        assert ledger_sync.ensure_fresh(s) is False and not ledger_sync.has_ledger(s)
