"""M4: payee keys, learned rules, local AI (mocked), Review page."""

import json
from datetime import date

import pytest
from sqlalchemy import select
from tests.test_m2_import import HEADER

from pfos.db.models import Account, Category, ImportBatch, Rule, Transaction
from pfos.db.session import session_scope
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc
from pfos.tagging import ai, engine, learned
from pfos.tagging.counterparty import extract


def test_counterparty_keys():
    assert extract("UPI/DR/624658828166/UDIT SIN/HDFC/7489061499/UPI").key == "UDITSIN"
    assert extract("UPI/NEHA SUNI/HDFC/632595675650/UPI").key == "NEHASUNI"  # Kotak format
    assert extract("NEFT*HSBC0400002*HSBCN2749*ACME TECH").key == "ACMETECH"
    assert extract("UPI/DR/1/LEAF N LOV/HDFC/vyapar.17569418/UPI").kind == "business"
    assert extract("UPI/DR/1/RAHUL S/SBIN/9876543210/UPI").kind == "person"


def statement(rows, opening=100000.0):
    bal, out = opening, [HEADER]
    for d, n, dr, cr in rows:
        bal = round(bal - dr + cr, 2)
        out.append(f"{d},{d},{n},,{dr or ''},{cr or ''},{bal:.2f}\n")
    return "".join(out).encode(), bal


@pytest.fixture
def env(logged_in, monkeypatch):
    monkeypatch.setattr(engine, "start_background", lambda: False)  # tests drive the AI explicitly
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
        cats = {c.name: c.id for c in s.scalars(select(Category))}
    return logged_in, ids, cats


def imp(c, mode, acct, name, data):
    with session_scope() as s:
        bid = svc.open_batch(s, mode).id
    c.post(f"/import/batch/{bid}/upload/{acct}", files=[("files", (name, data, "text/csv"))])
    c.post(f"/import/batch/{bid}/process")
    c.post(f"/import/batch/{bid}/commit")
    return bid


SEP = [
    ("01/09/2026", "UPI/DR/600000000001/LEAF N LOV/HDFC/vyapar.175/UPI", 70.0, 0),
    ("02/09/2026", "UPI/DR/600000000002/LEAF N LOV/HDFC/vyapar.175/UPI", 70.0, 0),
    ("05/09/2026", "NEFT*HSBC0400002*HSBCN2749*ACME TECH", 0, 150000.0),
    ("06/09/2026", "UPI/DR/600000000003/NEHA S/HDFC/vai@okhdfc/UPI", 6000.0, 0),
    ("07/09/2026", "UPI/DR/600000000004/NEHA S/HDFC/vai@okhdfc/UPI", 150.0, 0),
]


def test_bulk_choice_becomes_rule_and_applies_to_similar(env):
    c, ids, cats = env
    sbi = ids["SBI savings"]
    data, close = statement(SEP)
    imp(c, "initial", sbi, "sep.csv", data)
    with session_scope() as s:
        leaf = [t.id for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == "LEAFNLOV"))]
        salary = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH")).id
    r = c.post(
        "/transactions/bulk",
        data={
            "next": "/transactions",
            f"set_{leaf[0]}": f"expense|{cats['Cafés & Snacks']}",
            f"set_{salary}": f"income|{cats['Salary']}",
        },
    )
    assert "Also applied to 1 similar" in r.text
    with session_scope() as s:
        other = s.get(Transaction, leaf[1])
        assert other.category_id == cats["Cafés & Snacks"] and other.tag_source == "learned_rule"
        assert {r.counterparty_key for r in s.scalars(select(Rule))} == {"LEAFNLOV", "ACMETECH"}
    # next month: rules tag the new import, no review needed
    oct_rows = [
        ("01/10/2026", "UPI/DR/600000000009/LEAF N LOV/HDFC/vyapar.175/UPI", 70.0, 0),
        ("05/10/2026", "NEFT*HSBC0400002*HSBCN2749*ACME TECH", 0, 150000.0),
    ]
    data2, _ = statement(oct_rows, close)
    bid = imp(c, "monthly", sbi, "oct.csv", data2)
    with session_scope() as s:
        sm = json.loads(s.get(ImportBatch, bid).summary_json)["accounts"][str(sbi)]
        assert sm["learned"] == 2 and sm["review"] == 0
        sal = list(s.scalars(select(Transaction).where(Transaction.counterparty_key == "ACMETECH")))
        assert all(t.txn_type == "income" and t.category_id == cats["Salary"] for t in sal)


def test_owner_choices_are_never_overwritten(env):
    c, ids, cats = env
    sbi = ids["SBI savings"]
    imp(c, "initial", sbi, "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        a, b = [t.id for t in s.scalars(select(Transaction).where(Transaction.counterparty_key == "LEAFNLOV"))]
    c.post(
        "/transactions/bulk",
        data={"next": "/transactions", f"set_{b}": f"expense|{cats['Groceries & Quick Commerce']}"},
    )
    c.post("/transactions/bulk", data={"next": "/transactions", f"set_{a}": f"expense|{cats['Cafés & Snacks']}"})
    with session_scope() as s:
        assert s.get(Transaction, b).category_id == cats["Groceries & Quick Commerce"]  # your earlier choice stays


def test_lending_rule_only_for_big_amounts(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        big = s.scalar(
            select(Transaction).where(Transaction.counterparty_key == "NEHAS", Transaction.amount_paise == 600000)
        )
        small = s.scalar(
            select(Transaction).where(Transaction.counterparty_key == "NEHAS", Transaction.amount_paise == 15000)
        )
        big_id, small_id = big.id, small.id
    c.post("/transactions/bulk", data={"next": "/transactions", f"set_{big_id}": "lent|"})
    with session_scope() as s:
        assert s.get(Transaction, big_id).txn_type == "lent"
        assert s.get(Transaction, small_id).txn_type == "expense"  # ₹150 tea isn't a loan


def test_backfill_turns_existing_owner_tags_into_rules(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        a, b = list(s.scalars(select(Transaction).where(Transaction.counterparty_key == "LEAFNLOV")))
        a.txn_type, a.category_id, a.tag_source, a.review_status = (
            "expense",
            cats["Cafés & Snacks"],
            "owner",
            "reviewed",
        )
        for r in s.scalars(select(Rule)):
            s.delete(r)
        from pfos import settings_store
    settings_store.set("rules_backfilled", "")
    with session_scope() as s:
        res = learned.backfill(s)
        assert res["rules"] == 1 and res["applied"] == 1


class FakeAI:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, items, keys, examples=None):
        self.calls.append(items)
        out = []
        for it in items:
            for needle, ans in self.answers.items():
                if needle in it["text"]:
                    out.append(dict(ans, id=it["id"]))
        return out


def test_ai_job_one_question_per_payee_and_threshold(env, monkeypatch):
    c, ids, cats = env
    from pfos import settings_store

    settings_store.set("small_spend_limit", "0")  # this test is about the AI, not D74
    sbi = ids["SBI savings"]
    rows = SEP + [
        ("10/09/2026", "UPI/DR/600000000010/LEAF N LOV/HDFC/vyapar.175/UPI", 70.0, 0),
        ("11/09/2026", "UPI/DR/600000000011/MYSTERY SHOP/YESB/q123456/UPI", 999.0, 0),
    ]
    imp(c, "initial", sbi, "sep.csv", statement(rows)[0])
    fake = FakeAI(
        {
            "LEAF N LOV": {"type": "expense", "category": "Food & Dining › Cafés & Snacks", "confidence": 0.95},
            "ACME TECH": {"type": "income", "category": "Salary", "confidence": 0.97},
            "NEHA": {"type": "expense", "category": "UPI Payment", "confidence": 0.99},
            "MYSTERY": {"type": "expense", "category": "Shopping", "confidence": 0.4},
        }
    )
    monkeypatch.setattr(ai, "classify", fake)
    monkeypatch.setattr(
        ai, "status", lambda: {"ok": True, "models": ["qwen2.5:7b"], "model": "qwen2.5:7b", "error": ""}
    )
    engine.run_job()
    assert engine.STATUS["state"] == "review"  # answers in memory, waiting for the owner's OK
    texts = [it["text"] for batch in fake.calls for it in batch]
    assert sum("LEAF N LOV" in t for t in texts) == 1  # 3 transactions, asked once
    with session_scope() as s:  # nothing written while it ran
        assert not list(s.scalars(select(Transaction).where(Transaction.tag_source == "ai")))
        assert not s.scalar(select(Transaction).where(Transaction.ai_suggestion != ""))
    assert {p["name"] for p in engine.PROPOSALS if p["sure"]} >= {"Leaf N Lov"}
    engine.save()  # the sure ones, as ticked by default
    assert engine.STATUS["state"] == "done" and not engine.PROPOSALS
    with session_scope() as s:
        leaf = list(s.scalars(select(Transaction).where(Transaction.counterparty_key == "LEAFNLOV")))
        assert all(
            t.tag_source == "learned_rule" and t.category_id == cats["Cafés & Snacks"] for t in leaf
        )  # approved: a rule
        sal = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH"))
        assert sal.tag_source != "ai" and sal.category_id != cats["Salary"]  # money in: never sent to the AI
        big = s.scalar(select(Transaction).where(Transaction.amount_paise == 600000))
        assert big.tag_source != "ai" and big.review_status == "needs_review"  # ₹3,000+ to a person: you decide
        myst = s.scalar(select(Transaction).where(Transaction.counterparty_key == "MYSTERYSHOP"))
        assert myst.tag_source != "ai" and myst.ai_suggestion.startswith("expense|")  # low confidence → suggestion
    assert engine.STATUS["money_in"] >= 1


def test_ai_unavailable_is_reported(env, monkeypatch):
    monkeypatch.setattr(ai, "status", lambda: {"ok": False, "models": [], "error": "Local AI (Ollama) isn't reachable"})
    engine.run_job()
    assert engine.STATUS["state"] == "error" and "Ollama" in engine.STATUS["error"]


def test_ai_refuses_non_local_host(monkeypatch):
    monkeypatch.setattr(ai, "HOST", "http://example.com:11434")
    with pytest.raises(ai.AIUnavailable, match="non-local"):
        ai._call("/api/tags")


def test_review_page_groups_and_saves_with_rule(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    page = c.get("/review").text
    assert "Acme Tech" in page and "₹3,000+ to a person" in page
    with session_scope() as s:
        sal = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH")).id
    r = c.post("/review", data={"k_0": "ACMETECH|in", "ids_0": str(sal), "g_0": f"income|{cats['Salary']}", "r_0": "1"})
    assert "Saved 1" in r.text
    with session_scope() as s:
        assert s.get(Transaction, sal).review_status == "reviewed"
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "ACMETECH")).category_id == cats["Salary"]
    assert c.get("/settings/rules").status_code == 200


def test_small_person_upi_groups_are_not_sent_to_ai(env):
    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "sep.csv",
        statement([("01/09/2026", "UPI/DR/600000000021/RAMESH K/SBIN/9876543210/UPI", 200.0, 0)])[0],
    )
    with session_scope() as s:
        assert not engine._candidates(s)


def test_owner_short_name_is_own_transfer():
    from pfos.tagging.builtin_rules import classify, is_owner_payee, owner_aliases

    al = owner_aliases("Asha Verma")
    assert is_owner_payee("Asha Ve", al) and is_owner_payee("ASHA V", al) and is_owner_payee("ASHAVERMA", al)
    assert (
        not is_owner_payee("Asha", al) and not is_owner_payee("Asha Sharma", al) and not is_owner_payee("Arjun V", al)
    )
    assert classify("UPI/DR/1/Asha Ve/IDFB/ashav01/UPI", "out", 4000000, al).txn_type == "transfer"


def test_people_are_left_for_the_owner_not_the_ai(env, monkeypatch):
    c, ids, cats = env
    imp(
        c,
        "initial",
        ids["SBI savings"],
        "sep.csv",
        statement(
            [
                ("07/08/2026", "UPI/CR/600000000031/MEERA DEVI/SBIN/9876543210/Se", 0, 70000.0),
                ("08/08/2026", "UPI/DR/600000000032/RAMESH NAIR/ICIC/ramesh44@okicici/UPI", 6000.0, 0),
                ("09/08/2026", "UPI/DR/600000000033/MYSTERY SHOP/YESB/q123456789@ybl/UPI", 999.0, 0),
            ]
        )[0],
    )
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "models": [], "model": "x", "error": ""})
    fake = FakeAI({"MYSTERY": {"type": "expense", "category": "Shopping", "confidence": 0.6}})
    monkeypatch.setattr(ai, "classify", fake)
    engine.run_job()
    texts = [it["text"] for batch in fake.calls for it in batch]
    assert any("MYSTERY" in t for t in texts)
    assert not any("MEERA" in t or "RAMESH" in t for t in texts)  # a person: loan, family or own? you say
    assert engine.STATUS["people"] == 2
    engine.save()
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "MEERADEVI"))
        assert t.tag_source != "ai" and t.review_status == "needs_review" and t.ai_suggestion == ""


def test_maintenance_moves_old_ai_person_income_to_review(env):
    c, ids, cats = env
    with session_scope() as s:
        s.add(
            Transaction(
                account_id=ids["SBI savings"],
                date=date(2026, 8, 7),
                amount_paise=7000000,
                direction="in",
                txn_type="income",
                category_id=cats["Dividends"],
                raw_narration="UPI/CR/1/MEERA DEVI/SBIN/9876543210/Se",
                tag_source="ai",
                review_status="auto_ok",
                import_id=1,
            )
        )
        s.add(
            Transaction(
                account_id=ids["SBI savings"],
                date=date(2026, 4, 4),
                amount_paise=4000000,
                direction="out",
                txn_type="expense",
                category_id=cats["UPI Payment"],
                raw_narration="UPI/DR/1/Asha Ve/IDFB/ashav01/UPI",
                tag_source="builtin_rule",
                review_status="auto_ok",
                import_id=1,
            )
        )
    from pfos import settings_store

    settings_store.set("owner_full_name", "Asha Verma")
    settings_store.set("fix_person_income_ai", "")
    settings_store.set("fix_owner_short_name", "")
    with session_scope() as s:
        res = learned.maintenance(s)
        assert res == {"fix_person_income_ai": 1, "fix_owner_short_name": 1}
        assert s.scalar(select(Transaction).where(Transaction.raw_narration.contains("Asha Ve"))).txn_type == "transfer"


def test_review_can_create_a_custom_category(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    page = c.get("/review").text
    assert "+ New expense category" in page and "+ New income category" in page
    with session_scope() as s:
        sal = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH")).id
        food = s.scalar(select(Category).where(Category.name == "Food & Dining", Category.parent_id.is_(None))).id
        rahul = s.scalar(
            select(Transaction).where(Transaction.raw_narration.like("%NEHA%"), Transaction.amount_paise == 6000_00)
        )
        rahul_id, rahul_key = rahul.id, rahul.counterparty_key
    r = c.post(
        "/review",
        data={
            "k_0": "ACMETECH|in",
            "ids_0": str(sal),
            "g_0": "new|income",
            "nc_0": "Freelance  gigs",
            "r_0": "1",
            "k_1": f"{rahul_key}|out",
            "ids_1": str(rahul_id),
            "g_1": "new|expense",
            "nc_1": "Badminton",
            "np_1": str(food),
        },
    )
    assert "Added 2 new categories" in r.text and "Saved 2" in r.text
    with session_scope() as s:
        fl = s.scalar(select(Category).where(Category.name == "Freelance gigs"))
        bd = s.scalar(select(Category).where(Category.name == "Badminton"))
        assert fl.kind == "income" and fl.parent_id is None
        assert bd.kind == "expense" and bd.parent_id == food
        assert s.get(Transaction, sal).category_id == fl.id and s.get(Transaction, rahul_id).category_id == bd.id
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "ACMETECH")).category_id == fl.id
    # same name again reuses it; an empty name is skipped
    r = c.post(
        "/review",
        data={
            "k_0": f"{rahul_key}|out",
            "ids_0": str(rahul_id),
            "g_0": "new|expense",
            "nc_0": "badminton",
            "np_0": str(food),
        },
    )
    assert "Added" not in r.text
    r = c.post("/review", data={"k_0": f"{rahul_key}|out", "ids_0": str(rahul_id), "g_0": "new|expense", "nc_0": " "})
    assert "1 skipped" in r.text


def test_merchant_rules_and_ai_guards(monkeypatch):
    from pfos.tagging import builtin_rules

    monkeypatch.setattr(builtin_rules, "small_limit", lambda: 0)  # pure check; never read a real DB
    from pfos.tagging import engine
    from pfos.tagging.builtin_rules import classify
    from pfos.tagging.counterparty import extract

    for text, cat in [
        ("UPI/DR/519144653689/goindigo/UTIB/goindigo.p/UPII", "Travel"),
        ("UPI/DR/604162846857/Make My /UTIB/makemyt/UPI", "Travel"),
        ("UPI/DR/529112983948/Trends/JIOP/2306671243/UPI", "Clothing"),
        ("UPI/DR/661505943983/Play Arena/YESB/playarena@/UP", "Entertainment"),
    ]:
        assert classify(text, "out", 500000).category == cat
        assert extract(text).kind == "business"
    assert classify("UPI/DR/532845825853/Wintwealth/UTIB/cf1wintwea/Or", "out", 584900).txn_type == "investment"
    assert classify("UPI/DR/1/BATALA SINGH/SBIN/98/UPI", "out", 5000).category == "UPI Payment"
    assert classify("UPI/DR/1/JASPAL S/SBIN/98/UPI", "out", 5000).category == "UPI Payment"

    class C:
        def __init__(self, id, name, kind):
            self.id, self.name, self.kind, self.full_name = id, name, kind, name

    by_name = {"salary": C(1, "Salary", "income"), "upi payment": C(2, "UPI Payment", "expense")}
    assert engine._valid({"type": "income", "category": "Salary", "confidence": 0.9}, "in", by_name, "person") is None
    assert (
        engine._valid({"type": "expense", "category": "UPI Payment", "confidence": 1}, "out", by_name, "business")
        is None
    )
    assert (
        engine._valid({"type": "expense", "category": "UPI Payment", "confidence": 1}, "out", by_name, "person") is None
    )  # D73
    assert engine._valid({"type": "income", "category": "Salary", "confidence": 1}, "out", by_name, "business") is None
