"""Two-way sync between two hisabh databases (a laptop and a phone), all invented data."""

from contextlib import contextmanager
from datetime import date

import pytest
from sqlalchemy import func, select

from pfos import config
from pfos.db import session as dbs
from pfos.db.migrate import upgrade_to_latest
from pfos.db.models import Account, Category, Rule, Transaction
from pfos.sync import engine as sync


@pytest.fixture
def two(tmp_path, monkeypatch):
    dirs = {"laptop": tmp_path / "laptop", "phone": tmp_path / "phone"}

    @contextmanager
    def on(name):
        monkeypatch.setattr(config, "DATA_DIR", dirs[name])
        monkeypatch.setattr(config, "DB_PATH", dirs[name] / "finance.db")
        dbs.reset_engine()
        upgrade_to_latest()
        dbs.get_engine()
        with dbs.session_scope() as s:
            yield s
        dbs.reset_engine()

    return on


def _sync(on):
    with on("phone") as s:
        req = sync.request(s)
    with on("laptop") as s:
        resp = sync.merge(s, req)
    with on("phone") as s:
        done = sync.apply(s, resp)
    return resp, done


def _seed_laptop(s):
    food = s.scalar(select(Category).where(Category.name == "Food & Dining", Category.parent_id.is_(None)))
    a = Account(name="Demo bank", kind="bank", opening_balance_paise=1000_00, opening_date=date(2026, 1, 1))
    s.add(a)
    s.flush()
    for i in range(3):
        s.add(Transaction(account_id=a.id, date=date(2026, 11, i + 1), amount_paise=(i + 1) * 100_00, direction="out",
                          txn_type="expense", category_id=food.id, fingerprint=f"fp{i}", raw_narration=f"UPI/DR/{i}/CAFE/x"))  # fmt: skip
    s.add(
        Rule(
            counterparty_key="CAFE", counterparty_name="Cafe", direction="out", txn_type="expense", category_id=food.id
        )
    )


def test_first_sync_copies_everything_and_joins_default_categories(two):
    with two("laptop") as s:
        _seed_laptop(s)
        n_cats = s.scalar(select(func.count()).select_from(Category))
    with two("phone") as s:
        assert s.scalar(select(func.count()).select_from(Category)) == n_cats  # the same defaults, made separately
    resp, _ = _sync(two)
    assert resp["rekey"].get("categories")  # the phone's defaults took the laptop's ids: no duplicates
    assert not resp["report"]
    with two("phone") as s:
        assert s.scalar(select(func.count()).select_from(Category)) == n_cats
        t = s.scalar(select(Transaction).where(Transaction.fingerprint == "fp2"))
        assert t.amount_paise == 300_00 and s.get(Account, t.account_id).name == "Demo bank"
        assert s.get(Category, t.category_id).name == "Food & Dining"
    resp, done = _sync(two)  # nothing changed since: nothing moves
    assert resp["rows"] == {} and resp["deleted"] == {} and done["changed"] == 0


def test_changes_flow_both_ways_and_newest_wins(two):
    with two("laptop") as s:
        _seed_laptop(s)
    _sync(two)
    with two("phone") as s:  # on the phone: a new category, a line moved into it, a note
        food = s.scalar(select(Category).where(Category.name == "Food & Dining", Category.parent_id.is_(None)))
        cafe = Category(name="Cafes (invented)", kind="expense", parent_id=food.id)
        s.add(cafe)
        s.flush()
        s.scalar(select(Transaction).where(Transaction.fingerprint == "fp0")).category_id = cafe.id
        s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1")).note = "phone note"
    with two("laptop") as s:  # on the laptop: the same line's note too (older), and a rule deleted
        s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1")).note = "laptop note"
        s.delete(s.scalar(select(Rule).where(Rule.counterparty_key == "CAFE")))
    with two("phone") as s:  # the phone touches fp1 again, so it is the newer change
        s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1")).note = "phone note, later"
    resp, done = _sync(two)
    assert [r["kept"] for r in resp["report"]] == ["phone"] and "fp1" not in str(resp["report"])  # described in words
    with two("laptop") as s:
        t0 = s.scalar(select(Transaction).where(Transaction.fingerprint == "fp0"))
        assert s.get(Category, t0.category_id).name == "Cafes (invented)"
        assert s.get(Category, s.get(Category, t0.category_id).parent_id).name == "Food & Dining"
        assert s.scalar(select(Transaction).where(Transaction.fingerprint == "fp1")).note == "phone note, later"
    with two("phone") as s:
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "CAFE")) is None
    assert _sync(two)[0]["rows"] == {}  # and then they agree


def test_an_edit_beats_a_delete(two):
    with two("laptop") as s:
        _seed_laptop(s)
    _sync(two)
    with two("laptop") as s:
        s.delete(s.scalar(select(Transaction).where(Transaction.fingerprint == "fp2")))
    with two("phone") as s:
        s.scalar(select(Transaction).where(Transaction.fingerprint == "fp2")).note = "keep me"
    resp, _ = _sync(two)
    assert resp["report"] and resp["report"][0]["kept"] == "phone"
    with two("laptop") as s:
        assert s.scalar(select(Transaction).where(Transaction.fingerprint == "fp2")).note == "keep me"


def test_settings_sync_but_the_pin_stays(two):
    from pfos.db.models import Setting

    with two("laptop") as s:
        s.add(Setting(key="owner_name", value="Riya"))
        s.add(Setting(key="pin_hash", value="laptop-secret"))
    _sync(two)
    with two("phone") as s:
        assert s.get(Setting, "owner_name").value == "Riya"
        assert s.get(Setting, "pin_hash") is None


def test_a_new_phone_takes_the_laptops_name_not_the_one_typed_at_setup(two):
    from pfos.db.models import Setting

    with two("laptop") as s:
        s.add(Setting(key="owner_name", value="Riya Kapoor"))
    with two("phone") as s:  # set up later, so its value is newer
        s.add(Setting(key="owner_name", value="Riya"))
    resp, _ = _sync(two)
    assert not resp["report"]
    with two("phone") as s:
        assert s.get(Setting, "owner_name").value == "Riya Kapoor"
    with two("laptop") as s:
        assert s.get(Setting, "owner_name").value == "Riya Kapoor"
