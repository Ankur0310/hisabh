"""M2: the merchants/ directory (the format CI checks) and how L3 uses it."""

import json
import re

import pytest
from sqlalchemy import select
from tests.test_m4_learning import env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import Category, Transaction
from pfos.db.session import session_scope
from pfos.parakh import engine, merchant_db
from pfos.parakh.categories import DEFAULT_KEYS, ids_by_name
from pfos.parakh.taxonomy import BY_KEY
from pfos.tagging.counterparty import extract
from pfos.tagging.merchants import find, find_hit

FOLDER = merchant_db.folder()
SCHEMA = json.loads((FOLDER / "schema.json").read_text())
ENTRY = SCHEMA["properties"]["merchants"]["items"]
# words that are names of people or everyday words: never an alias on their own
NEVER_ALONE = {
    "AMIT", "ANIL", "ANKIT", "ARJUN", "ASHA", "DEEPAK", "GITA", "KUMAR", "LAKSHMI", "MOHAN", "PRIYA", "RAHUL",
    "RAJ", "RAJESH", "RAM", "RAVI", "SANJAY", "SHARMA", "SINGH", "SUNIL", "VIJAY", "ALLEN", "MAX", "NAVI",
    "SOCIAL", "SUGAR", "BOUNCE", "DIGIT", "SPECTRA", "PORTER", "ABHI", "AMUL", "ZARA", "INDIA", "BANK", "PAY",
    "STORE", "SHOP", "CARE", "TRUST", "FRESH", "SMART", "STAR", "MORE", "BEST", "PRIME", "TRENDS", "METRO",
}  # fmt: skip


def _check(value, spec, where):
    if "enum" in spec:
        assert value in spec["enum"], where
    if spec.get("type") == "string":
        assert isinstance(value, str) and len(value) >= spec.get("minLength", 0), where
        if "pattern" in spec:
            assert re.search(spec["pattern"], value), (where, value)
    if spec.get("type") == "array":
        assert isinstance(value, list), where
        for v in value:
            _check(v, spec["items"], where)


def test_every_file_matches_the_schema():
    files = merchant_db.merchant_files()
    assert len(files) >= 10
    for p in files:
        data = json.loads(p.read_text())
        assert set(data) == {"merchants"}, p.name
        for e in data["merchants"]:
            assert set(e) == set(ENTRY["required"]), (p.name, e.get("id"))
            for field, spec in ENTRY["properties"].items():
                _check(e[field], spec, f"{p.name}:{e['id']}.{field}")


def test_ids_keys_and_aliases_are_sound():
    entries = merchant_db.read_entries()
    assert len(entries) >= 500
    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids))
    seen: dict[tuple, str] = {}
    gateways = {tuple(merchant_db.words(g)) for g in merchant_db.gateways()}
    for e in entries:
        assert e["category"] in BY_KEY, e["id"]
        assert e["_file"] == e["category"].split(".")[0] + ".json", e["id"]  # filed by group
        assert e["aliases"] or e["handles"], e["id"]
        for a in e["aliases"]:
            w = tuple(merchant_db.words(a))
            assert seen.get(w, e["id"]) == e["id"], (a, e["id"], seen.get(w))
            assert w not in gateways, a
            assert not (len(w) == 1 and (w[0] in NEVER_ALONE or len(w[0]) < 3)), a
            seen[w] = e["id"]


def test_lookup_by_handle_and_by_name():
    assert find("UPI/DR/1/ANY NAME/YESB/zepto@ybl/UPI").name == "Zepto"
    assert find("POS 4521 APOLLO HOSPITALS BLR").name == "Apollo Hospitals"  # longest name wins
    assert find("POS 4521 APOLLO PHARMACY BLR").name == "Apollo"
    assert find("POS BIG BASKET BLR").name == "BigBasket"  # spaces don't matter
    assert find("ECOM DOMINO'S PIZZA").name == "Domino's"
    assert find("NEFT LALPATHLABS 123").name == "Dr Lal PathLabs"
    assert find("UPI/DR/1/VIJAY KUMAR/YESB/vijay12@ybl/UPI") is None
    assert find_hit("UPI/DR/1/X/YESB/zepto@ybl/UPI").by == "handle"


@pytest.mark.parametrize(
    ("text", "conf", "status"),
    [
        ("UPI/DR/1/X/YESB/lenskart@ybl/UPI", 0.97, "auto_ok"),  # confirmed, by handle
        ("POS 4521XXXX1234 SHOPPERS STOP MUMBAI", 0.9, "auto_ok"),  # confirmed, by name
        ("UPI/DR/1/TANISHQ SHARMA/ICIC/9876543210@okicici/UPI", 0.6, "needs_review"),  # a person's name
    ],
)
def test_l3_confidence(text, conf, status):
    d = engine.decide(text, "out", 250000)
    assert (d.layer, d.confidence, d.review_status) == ("L3", conf, status), d


def test_a_person_with_a_brand_name_stays_a_person():
    assert extract("UPI/DR/1/TANISHQ SHARMA/ICIC/9876543210@okicici/UPI").kind == "person"
    assert extract("UPI/DR/1/TANISHQ/HDFC/tanishq.store@hdfcbank/UPI").kind == "business"


def test_suggested_entries_only_suggest(tmp_path, monkeypatch):
    (tmp_path / "food.json").write_text(
        json.dumps(
            {
                "merchants": [
                    dict(id="chai-kona", name="Chai Kona", aliases=["CHAI KONA"], handles=[], shop_type="tea stall",
                         category="food.cafe", status="suggested", source="shared", added="2026-12-02")
                ]
            }
        )
    )  # fmt: skip
    monkeypatch.setenv("PFOS_MERCHANTS_DIR", str(tmp_path))
    d = engine.decide("POS CHAI KONA PUNE", "out", 4000)
    assert (d.layer, d.key, d.review_status) == ("L3", "food.cafe", "needs_review")
    assert "not yet confirmed" in d.why


def test_gateways_come_from_the_file():
    from pfos.parakh import l0_clean

    assert "RAZORPAY" in l0_clean.GATEWAYS and "BILLDESK" in l0_clean.GATEWAYS


def test_every_default_category_has_its_own_key():
    assert len(set(DEFAULT_KEYS.values())) == len(DEFAULT_KEYS)


def test_a_renamed_category_still_gets_its_lines(env):  # noqa: F811
    c, ids, cats = env
    with session_scope() as s:
        fd = s.get(Category, cats["Food Delivery"])
        assert fd.key == "food.delivery"
        fd.name = "Swiggy and co"
    with session_scope() as s:
        assert ids_by_name(s)["Food Delivery"] == cats["Food Delivery"]
    settings_store.set("small_spend_limit", "0")
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "r.csv",
        statement([("01/09/2026", "UPI/DR/600000000111/SWIGGY/ICIC/swiggy.stores@icici/Pay", 300.0, 0)])[0],
    )
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "SWIGGY"))
        assert t.category_id == cats["Food Delivery"]


def test_upgrade_checks_default_rows_against_the_bigger_list(env):  # noqa: F811
    from datetime import date

    from pfos import config
    from pfos.tagging import learned

    c, ids, cats = env
    with session_scope() as s:
        s.add(
            Transaction(
                account_id=ids["SBI savings"],
                date=date(2026, 8, 7),
                amount_paise=320000,
                direction="out",
                txn_type="expense",
                category_id=cats["Miscellaneous"],
                raw_narration="POS 4521XXXX1234 SHOPPERS STOP MUMBAI",
                counterparty_key="SHOPPERSSTOP",
                counterparty_kind="unknown",
                tag_source="builtin_rule",
                review_status="needs_review",
                note="Rule: Card purchase (default)",
                import_id=1,
            )
        )
    settings_store.set("known_merchants_v1", "1")
    settings_store.set("merchant_db_v1", "")
    before = set((config.DATA_DIR / "backups").glob("*before-merchant-db*"))
    with session_scope() as s:
        res = learned.maintenance(s)
    assert res.get("merchant_db_v1", 0) >= 1
    assert len(set((config.DATA_DIR / "backups").glob("*before-merchant-db*")) - before) == 1
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "SHOPPERSSTOP"))
        assert t.category_id == cats["Shopping"] and t.review_status == "auto_ok"
