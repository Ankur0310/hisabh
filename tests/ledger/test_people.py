"""People across names: same UPI = same person; one name with two UPI ids = two people; questions; merge; who owes what."""

from datetime import date

from sqlalchemy import select

from pfos.db.ledger_tables import PersonRow
from pfos.db.models import Account, Transaction
from pfos.legacy import v0
from pfos.people import service as people
from pfos.people.identity import Sighting, cluster, shared_keys, similar
from pfos.store import ledger as store

D = date(2026, 11, 1)


def test_same_upi_id_under_two_spellings_is_one_person():
    cs = cluster([Sighting("ABHAYG", "abhay.g", "ABHAY G"), Sighting("ABHA", "abhay.g", "ABHA")])
    assert len(cs) == 1 and cs[0].keys == {"ABHAYG", "ABHA"}


def test_one_name_with_two_upi_ids_is_two_people_and_the_bare_name_decides_nothing():
    seen = [
        Sighting("NEHAS", "nehasharma", "NEHA S"),
        Sighting("NEHAS", "nehasingh9", "NEHA S"),
        Sighting("NEHAS", "", "NEHA S"),
    ]
    assert shared_keys(seen) == {"NEHAS"}
    cs = cluster(seen)
    assert sorted(c.upis for c in cs) == [{"nehasharma"}, {"nehasingh9"}]
    assert all("key:NEHAS" not in c.nodes for c in cs)


def test_similar_names():
    assert similar("ABHA", "ABHAY G") and similar("RAHUL K", "RAHUL KUMAR")
    assert not similar("RAHUL", "PRIYA") and not similar("AB", "ABC")


def seed(s):
    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=100000_00, opening_date=D)
    s.add(sbi)
    s.flush()

    def t(day, amt, direction, ttype, name, upi):
        s.add(
            Transaction(
                account_id=sbi.id,
                date=date(2026, 11, day),
                amount_paise=amt,
                direction=direction,
                txn_type=ttype,
                counterparty_key=name.replace(" ", "").upper(),
                counterparty_name=name,
                raw_narration=f"UPI/{'DR' if direction == 'out' else 'CR'}/{day}/{name.upper()}/SBIN/{upi}/x",
            )
        )

    t(1, 5000_00, "out", "lent", "Neha S", "nehasharma")  # one Neha
    t(2, 3000_00, "out", "lent", "Neha S", "nehasingh9")  # another Neha, same bank name
    t(10, 3000_00, "in", "lent_repayment", "Neha S", "nehasingh9")
    t(3, 4000_00, "out", "lent", "Abhay G", "abhay.g")
    t(12, 1500_00, "in", "lent_repayment", "Abha", "abhay.g")  # same UPI, cut-off name
    t(4, 6000_00, "out", "lent", "Rahul K", "rahulk01")
    t(14, 2000_00, "in", "lent_repayment", "Rahul Kumar", "rk.kumar")  # similar name, different UPI: ask


def converted(db):
    with db.session_scope() as s:
        seed(s)
    with db.session_scope() as s:
        return v0.convert(s)


def test_people_balances_and_who_owes_what(db):
    rep = converted(db)
    assert rep.people["people_created"] == 5 and rep.people["shared_names"] == 1
    with db.session_scope() as s:
        v = {x.person.key: x for x in people.views(s)}
        assert v["abhay-g"].owes_me == 2500_00 and set(v["abhay-g"].upis) == {"abhay.g"}
        sharma = people.resolve(s, "", "nehasharma")
        singh = people.resolve(s, "", "nehasingh9")
        assert sharma.id != singh.id
        assert v[sharma.key].owes_me == 5000_00 and v[singh.key].owes_me == 0
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []
        assert rep.obligations == {
            "open": 4,
            "settled": 1,
            "repaid_more_than_recorded": 1,
        }  # Rahul Kumar: repaid, no lending under that UPI, so it stays open as money I may owe back


def test_questions_name_shared_and_ask_about_similar(db):
    converted(db)
    with db.session_scope() as s:
        qs = people.questions(s)
        kinds = sorted(q.kind for q in qs)
        assert "name them" in kinds and "same?" in kinds
        named = next(q for q in qs if q.kind == "name them")
        for p, n in zip(named.people, ("Neha Sautam", "Neha Supta"), strict=True):
            people.rename(s, p.key, n)
        assert all(q.kind != "name them" for q in people.questions(s))


def test_merge_moves_lines_and_balances_and_is_remembered(db):
    converted(db)
    with db.session_scope() as s:
        rahul = people.resolve(s, "", "rahulk01")
        kumar = people.resolve(s, "", "rk.kumar")
        moved = people.merge(s, rahul.key, kumar.key)
        assert moved == 1
        people.rebuild_obligations(s)
    with db.session_scope() as s:
        v = {x.person.key: x for x in people.views(s)}
        assert v[rahul.key].owes_me == 4000_00 and kumar.key not in v
        assert people.resolve(s, "", "rk.kumar").key == rahul.key
        assert all(
            q.kind != "same?" or {p.key for p in q.people} != {rahul.key, kumar.key} for q in people.questions(s)
        )
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_different_answer_stops_the_question(db):
    converted(db)
    with db.session_scope() as s:
        rahul = people.resolve(s, "", "rahulk01")
        kumar = people.resolve(s, "", "rk.kumar")
        people.mark_different(s, rahul.key, kumar.key)
        assert not any({p.key for p in q.people} == {rahul.key, kumar.key} for q in people.questions(s))


def test_people_pages(logged_in):
    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    page = logged_in.get("/people")
    assert page.status_code == 200 and "about people" in page.text  # questions now live in the Inbox
    page = logged_in.get("/inbox?g=person")  # the "people to name or join" card
    assert page.status_code == 200 and "Same person?" in page.text
    pid = page.text.split("Same person?")[0].rsplit("/inbox?q=", 1)[1].split('"')[0]
    assert "look alike" in logged_in.get(f"/inbox?q={pid}").text
    with session_scope() as s:
        rahul, kumar = people.resolve(s, "", "rahulk01").key, people.resolve(s, "", "rk.kumar").key
    r = logged_in.post("/people/same", data={"keep": rahul, "drop": kumar, "next": "/inbox"}, follow_redirects=True)
    assert r.status_code == 200 and "Merged" in r.text and "<h1>Inbox</h1>" in r.text
    r = logged_in.post("/people/rename", data={"key": rahul, "name": "Rahul Kumar"}, follow_redirects=True)
    assert "Rahul Kumar" in r.text


def test_people_questions_join_or_keep_apart_and_the_inbox_stays_on_them(logged_in):
    import re

    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    page = logged_in.get("/inbox?g=person").text
    assert "Yes, the same person: join them" in page and "No, different people" in page
    assert page.count(">Save name<") == 0  # one answer for the card, names saved with it
    n0 = page.count('class="pick')
    keys = re.findall(r'name="keys" value="([^"]+)"', page)
    assert len(keys) >= 2
    r = logged_in.post("/people/answer", data={"all": keys, "keys": keys, "answer": "different"})
    assert "different people" in r.text
    after = logged_in.get("/inbox").text  # back from an answer: still on the people questions
    assert re.search(r'class="kind-card on" href="/inbox\?g=person"', after) or n0 == 1
    with session_scope() as s:
        assert not any({p.key for p in q.people} == set(keys) for q in people.questions(s))


def test_join_two_people_from_the_inbox(logged_in):
    import re

    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
        before = len(people.active_people(s))
    page = logged_in.get("/inbox?g=person").text
    keys = re.findall(r'name="keys" value="([^"]+)"', page)
    r = logged_in.post("/people/answer", data={"all": keys, "keys": keys, "answer": "same", "name": "Rahul Kumar"})
    assert "into one person (Rahul Kumar)" in r.text
    with session_scope() as s:
        assert len(people.active_people(s)) == before - (len(keys) - 1)
        assert s.scalar(select(PersonRow).where(PersonRow.key == keys[0])).name == "Rahul Kumar"


def test_look_alike_names_are_one_question_and_join_under_one_name(logged_in):
    import re

    from pfos.db.session import session_scope

    with session_scope() as s:
        a = Account(name="Bank", kind="bank", source_parser="generic_bank", opening_date=date(2026, 1, 1))
        s.add(a)
        s.flush()
        for i, (name, upi) in enumerate(
            [("RITESH", "9000000001@okaxis"), ("RITESHA", "9000000002@okaxis"), ("RITESH S", "9000000003@ybl"),
             ("MOHAN", "9000000004@ybl")]
        ):  # fmt: skip
            s.add(Transaction(account_id=a.id, date=date(2026, 2, 1 + i), amount_paise=5000_00, direction="out",
                              txn_type="lent", raw_narration=f"UPI/DR/{i}/{name}/HDFC/{upi}/UPI",
                              counterparty_key=name.replace(" ", ""), counterparty_name=name.title()))  # fmt: skip
    with session_scope() as s:
        v0.convert(s)
        qs = [q for q in people.questions(s) if q.kind == "same?"]
        assert len(qs) == 1 and {p.name for p in qs[0].people} == {"Ritesh", "Ritesha", "Ritesh S"}
    page = logged_in.get("/inbox?g=person").text
    assert "3 names look alike" in page and "Join the ticked ones" in page and page.count('name="name"') == 1
    keys = re.findall(r'name="all" value="([^"]+)"', page)
    ritesha = next(k for k in keys if k.endswith("ritesha"))
    ticked = [k for k in keys if k != ritesha]  # Ritesha is someone else
    r = logged_in.post("/people/answer", data={"all": keys, "keys": ticked, "answer": "same", "name": "Ritesh S"})
    assert "Joined 2 names into one person (Ritesh S)" in r.text
    with session_scope() as s:
        names = sorted(p.name for p in people.active_people(s))
        assert "Ritesh S" in names and "Ritesha" in names and "Mohan" in names and len(names) == 3
        assert not [q for q in people.questions(s) if q.kind == "same?"]  # nothing left to ask
