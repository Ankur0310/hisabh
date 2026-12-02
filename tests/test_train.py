"""D69: Train page — 5–10 payees at a time, biggest money first; ✓ / ✗ / skip; report card; facts; chat."""

from sqlalchemy import select
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos import settings_store
from pfos.db.models import Category, Rule, Transaction
from pfos.db.session import session_scope
from pfos.tagging import ai, engine, train


def test_cards_biggest_first_and_verdicts(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    page = c.get("/ai").text
    assert "Teach the AI" in page and "/settings/rules" in page
    assert c.get("/train", follow_redirects=False).headers["location"] == "/inbox?g=category"
    with session_scope() as s:
        gs = train.groups(s)
    assert gs[0]["total"] >= gs[-1]["total"]
    names = [g["key"] for g in gs]
    acme = gs[names.index("ACMETECH")]
    vai = gs[names.index("NEHAS")]
    rent = cats["Rent & Housing"]
    acme["value"] = f"income|{cats['Salary']}"  # as if the AI had suggested Salary
    form = {
        "n": "5",
        "v_0": "ok",
        "s_0": acme["value"],
        "ids_0": ",".join(map(str, acme["ids"])),
        "src_0": "ai",
        "lbl_0": "Salary",
        "r_0": "1",
        "v_1": "change",
        "c_1": f"expense|{rent}",
        "s_1": vai["value"],
        "ids_1": ",".join(map(str, vai["ids"])),
        "src_1": "ai",
        "lbl_1": vai["label"],
    }  # no r_1 → don't remember
    r = c.post("/train", data=form)
    assert "Saved 2 payee(s) (1 corrected)" in r.text
    with session_scope() as s:
        assert all(s.get(Transaction, i).review_status == "reviewed" for i in acme["ids"] + vai["ids"])
        assert all(s.get(Transaction, i).category_id == rent for i in vai["ids"])
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "ACMETECH")) is not None
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "NEHAS")) is None
        left = [g["key"] for g in train.groups(s)]
    assert "ACMETECH" not in left and "NEHAS" not in left
    rep = train.report()
    assert rep["ai_n"] == 2 and rep["ai"] == 50 and ("Rent & Housing", 1) in rep["wrong_by"]


def test_learning_mode_and_facts(env):
    c, ids, cats = env
    c.post("/train/mode", data={"learning": "1"})
    assert engine.threshold() > 1
    c.post("/train/mode", data={"learning": "0"})
    assert engine.threshold() == 0.85
    c.post("/train/fact", data={"fact": "YOGESH K is my landlord: payments are Rent & Housing"})
    assert "landlord" in ai.build_prompt([], [])
    c.post("/train/fact/0/delete")
    assert ai.facts() == []


def test_chat_proposes_changes(env, monkeypatch):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        g = next(g for g in train.groups(s) if g["key"] == "NEHAS")
    monkeypatch.setattr(
        ai,
        "teach",
        lambda msg, cards, e, i: {
            "reply": "Theek hai",
            "fact": "NEHA S pays rent share",
            "actions": [{"card": 1, "type": "expense", "category": "Rent & Housing"}],
        },
    )
    j = c.post("/train/chat", json={"message": "card 1 is rent", "cards": [{"i": 1, "gid": g["gid"]}]}).json()
    assert j["reply"] == "Theek hai" and j["fact"]
    assert j["actions"] == [{"card": 1, "value": f"expense|{cats['Rent & Housing']}", "label": "Rent & Housing"}]


def test_recheck_only_suggests(env, monkeypatch):
    c, ids, cats = env
    shop = ("12/09/2026", "UPI/DR/600000000012/MYSTERY SHOP/YESB/q123456789@ybl/UPI", 999.0, 0)
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP + [shop])[0])
    monkeypatch.setattr(ai, "status", lambda: {"ok": True, "error": ""})
    monkeypatch.setattr(
        ai,
        "classify",
        lambda items, k, ex=None: [
            {"id": it["id"], "type": "expense", "category": "Travel", "confidence": 0.99} for it in items
        ],
    )
    with session_scope() as s:
        before = {t.id: (t.txn_type, t.category_id) for t in s.scalars(select(Transaction))}
    engine.run_job(recheck=True)
    assert engine.STATUS["state"] == "review", engine.STATUS
    engine.save()  # nothing is ticked on a re-check: all are kept as suggestions
    assert engine.STATUS["state"] == "done", engine.STATUS
    with session_scope() as s:
        after = {t.id: (t.txn_type, t.category_id) for t in s.scalars(select(Transaction))}
        assert after == before  # nothing applied
        assert s.scalar(select(Transaction).where(Transaction.ai_suggestion.like("expense|%")))


def test_new_category_from_a_card(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        g = next(g for g in train.groups(s) if g["key"] == "NEHAS")
    page = c.get("/inbox?g=category").text  # the Inbox category card offers a new category
    assert "+ New expense category" in page or "+ New income category" in page
    r = c.post(
        "/train",
        data={
            "v_0": "change",
            "c_0": "new|expense",
            "nc_0": "Family",
            "ids_0": ",".join(map(str, g["ids"])),
            "s_0": g["value"],
            "src_0": g["source"],
            "lbl_0": g["label"],
            "r_0": "1",
        },
    )
    assert "Saved 1 payee(s)" in r.text
    with session_scope() as s:
        fam = s.scalar(select(Category).where(Category.name == "Family", Category.kind == "expense"))
        assert fam and all(s.get(Transaction, i).category_id == fam.id for i in g["ids"])
        assert s.scalar(select(Rule).where(Rule.counterparty_key == "NEHAS")).category_id == fam.id


def test_card_rows_single_override_and_statement_link(env):
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")  # keep the ₹150 row as a card
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        g = next(g for g in train.groups(s) if g["key"] == "NEHAS")
    assert len(g["rows"]) == 2 and g["rows"][0]["file_id"] and g["handle"] == "vai@okhdfc"
    pdf = c.get(f"/import/file/{g['rows'][0]['file_id']}/original")
    assert pdf.status_code == 200 and b"NEHA" in pdf.content
    big = max(g["rows"], key=lambda r: r["amount"])["id"]
    small = min(g["rows"], key=lambda r: r["amount"])["id"]
    r = c.post(
        "/train",
        data={
            "v_0": "change",
            "c_0": f"expense|{cats['Food & Dining']}",
            "ids_0": f"{big},{small}",
            "s_0": g["value"],
            "src_0": g["source"],
            "lbl_0": g["label"],
            f"row_{big}": f"expense|{cats['Rent & Housing']}",
        },
    )
    assert "1 single row(s) changed" in r.text
    with session_scope() as s:
        assert s.get(Transaction, big).category_id == cats["Rent & Housing"]
        assert s.get(Transaction, small).category_id == cats["Food & Dining"]


def test_skip_moves_card_aside_and_can_come_back(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        first = train.groups(s)[0]
    r = c.post("/train", data={"v_0": "skip", "gid_0": first["gid"], "ids_0": ",".join(map(str, first["ids"]))})
    assert "brought back below" in r.text and "1 payee you skipped" in r.text
    assert first["gid"] in train.skipped()
    r = c.post("/train/unskip", follow_redirects=True)
    assert "back in the list" in r.text and not train.skipped()


def test_upi_payment_is_never_a_correct_answer(env):
    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        g = next(g for g in train.groups(s) if g["key"] == "NEHAS")
        assert g["must_choose"] and g["source"] == "default" and g["conf"] == 0
    r = c.post(
        "/train",
        data={
            "v_0": "ok",
            "s_0": f"expense|{cats['UPI Payment']}",
            "ids_0": ",".join(map(str, g["ids"])),
            "src_0": "default",
            "lbl_0": "UPI Payment",
            "gid_0": g["gid"],
        },
    )
    assert "Saved 0 payee(s)" in r.text


def test_old_ai_upi_answers_go_back_to_default(env):
    from pfos.tagging import learned

    c, ids, cats = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.raw_narration.like("%NEHA%")))
        t.tag_source, t.tag_confidence, t.note = "ai", 1.0, "AI (100%)"
        tid = t.id
    with session_scope() as s:
        assert learned._fix_upi_default(s) >= 1
    with session_scope() as s:
        assert s.get(Transaction, tid).note == "Rule: UPI payment (default)"
        _, exp, _ = engine._cat_maps(s)
        assert "UPI Payment" not in exp


def test_small_spends_setting(env):
    c, ids, cats = env
    settings_store.set("small_spend_limit", "0")
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    r = c.post("/train/small", data={"limit": "500"})
    assert "under ₹500" in r.text
    with session_scope() as s:
        small = s.scalar(select(Category).where(Category.name == "Small daily spends")).id
        leaf = list(s.scalars(select(Transaction).where(Transaction.raw_narration.like("%LEAF N LOV%"))))
        big = s.scalar(select(Transaction).where(Transaction.amount_paise == 6000_00))
        assert all(t.category_id == small for t in leaf) and big.category_id != small  # ₹70 yes, ₹6,000 no
        keys = [g["key"] for g in train.groups(s)]
    assert "LEAFNLOV" not in keys  # no card for small spends
    c.post("/train/small", data={"limit": "0"})
    with session_scope() as s:
        assert all(s.get(Transaction, t.id).category_id == cats["UPI Payment"] for t in leaf)


def test_a_checked_line_with_no_category_is_still_asked(env):
    c, ids, _ = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    with session_scope() as s:
        t = s.scalar(select(Transaction).where(Transaction.counterparty_key == "ACMETECH"))
        t.txn_type, t.category_id, t.review_status, t.tag_source = "unclassified", None, "reviewed", "owner"
        tid = t.id
    with session_scope() as s:
        assert tid in {i for g in train.groups(s) for i in g["ids"]}
