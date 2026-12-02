"""Money from a friend that matches no loan: shown with candidate bills; answering moves the share off my spend."""

from datetime import date

from pfos.db.models import Account, Category, Transaction
from pfos.legacy import v0
from pfos.match import shares
from pfos.people import service as people
from pfos.store import ledger as store

D = date(2026, 11, 1)


def seed(s):
    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=50000_00, opening_date=D)
    s.add(sbi)
    s.flush()
    dining = s.query(Category).filter_by(name="Restaurants", kind="expense").one()
    s.add(
        Transaction(
            account_id=sbi.id,
            date=date(2026, 11, 5),
            amount_paise=3000_00,
            direction="out",
            txn_type="expense",
            category_id=dining.id,
            fingerprint="bill",
            import_id=None,
            raw_narration="UPI/DR/1/TOIT/YESB/toit/x",
        )
    )
    s.add(
        Transaction(
            account_id=sbi.id,
            date=date(2026, 11, 6),
            amount_paise=800_00,
            direction="out",
            txn_type="expense",
            category_id=dining.id,
            fingerprint="cab",
            raw_narration="UPI/DR/2/UBER/YESB/uber/x",
        )
    )
    # Rahul sends his share; V0 called it a loan repayment although no loan exists
    s.add(
        Transaction(
            account_id=sbi.id,
            date=date(2026, 11, 7),
            amount_paise=1000_00,
            direction="in",
            txn_type="lent_repayment",
            counterparty_key="RAHULK",
            counterparty_name="Rahul K",
            fingerprint="pay",
            raw_narration="UPI/CR/3/RAHUL K/SBIN/rahulk01/x",
        )
    )


def with_lines(db, extra=()):
    """Convert, giving the rows statement lines (fingerprints) like real imports. extra: more rows (kwargs)."""
    from pfos.db.models import ImportBatch, ImportFile

    with db.session_scope() as s:
        seed(s)
        sbi = s.query(Account).one()
        for kw in extra:
            s.add(Transaction(account_id=sbi.id, **kw))
        b = ImportBatch(mode="initial", status="committed")
        s.add(b)
        s.flush()
        f = ImportFile(
            batch_id=b.id,
            account_id=s.query(Account).one().id,
            original_name="x.pdf",
            stored_path="",
            file_hash="h" * 64,
            kind="pdf",
            status="committed",
        )
        s.add(f)
        s.flush()
        for t in s.query(Transaction):
            t.import_id = f.id
    with db.session_scope() as s:
        v0.convert(s)


def test_payment_without_a_loan_is_listed_with_the_dinner_first(db):
    with_lines(db)
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        assert (u.person_name, u.amount_paise) == ("Rahul K", 1000_00)
        bills = shares.suggestions(s, u)
        assert bills[0].text.startswith("UPI/DR/1/TOIT") and bills[0].ways == 3
        assert all(b.total_paise > u.amount_paise for b in bills)


def test_answering_share_moves_it_off_my_spend_and_clears_the_friend(db):
    with_lines(db)
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        shares.answer(s, u, "share", shares.suggestions(s, u)[0])
    with db.session_scope() as s:
        b = store.account_balances(s)
        rahul = people.resolve(s, "", "rahulk01")
        assert b["Expenses:Food & Dining:Restaurants"] == 3000_00 - 1000_00 + 800_00
        assert b.get(f"Assets:Receivable:{rahul.key}", 0) == 0
        assert shares.unexplained(s) == []
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_other_answers_and_replay_after_rebuild(db):
    with_lines(db)
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        shares.answer(s, u, "income")
        assert shares.unexplained(s) == []
        assert store.account_balances(s)["Income:Gifts and other"] == -1000_00


def test_share_answer_is_replayed_by_the_converter(db):
    from pfos.db.ledger_tables import ShareAnswerRow

    with db.session_scope() as s:
        s.add(ShareAnswerRow(payment_fp="pay", kind="share", bill_fp="bill", amount_paise=1000_00))
    with_lines(db)
    with db.session_scope() as s:
        assert shares.unexplained(s) == []
        assert store.account_balances(s)["Expenses:Food & Dining:Restaurants"] == 2800_00


def test_shares_page(logged_in):
    from pfos.db.session import session_scope

    db = type("Db", (), {"session_scope": staticmethod(session_scope)})
    with_lines(db)
    page = logged_in.get("/people/shares")
    assert page.status_code == 200 and "Rahul K" in page.text and "÷3" in page.text
    with session_scope() as s:
        u = shares.unexplained(s)[0]
        bill = shares.suggestions(s, u)[0]
    r = logged_in.post(
        "/people/shares", data={"entry_id": u.entry_id, "choice": f"bill:{bill.entry_id}"}, follow_redirects=True
    )
    assert "share of the 05 Nov bill" in r.text and "Every payment from a friend is explained" in r.text


def _paid_rahul(day, fp="back"):
    return dict(
        date=day,
        amount_paise=1000_00,
        direction="out",
        txn_type="lent",  # the old app's guess: a new loan
        counterparty_key="RAHULK",
        counterparty_name="Rahul K",
        fingerprint=fp,
        raw_narration="UPI/DR/4/RAHUL K/SBIN/rahulk01/x",
    )


def test_friend_paid_first_and_i_paid_back_soon_is_not_asked(db):
    with_lines(db, [_paid_rahul(date(2026, 11, 20))])
    with db.session_scope() as s:
        assert shares.unexplained(s) == []  # my payment settles his: he lent it, I returned it
        rahul = people.resolve(s, "", "rahulk01")
        v = {x.person.key: x for x in people.views(s)}[rahul.key]
        assert v.open_items == 0


def test_paying_back_months_later_still_asks(db):
    with_lines(db, [_paid_rahul(date(2027, 4, 1))])
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        assert u.amount_paise == 1000_00


def _spent_on_rahul(day, fp="lunch"):

    return dict(
        date=day,
        amount_paise=1000_00,
        direction="out",
        txn_type="expense",  # tagged as my spending, though it went to Rahul
        category_id=None,
        counterparty_key="RAHULK",
        counterparty_name="Rahul K",
        fingerprint=fp,
        raw_narration="UPI/DR/5/RAHUL K/SBIN/rahulk01/x",
    )


def test_my_own_payment_to_the_friend_comes_first_and_settles_it(db):
    from pfos.db.models import Category

    with db.session_scope() as s:
        cat = s.query(Category).filter_by(name="Restaurants", kind="expense").one().id
    with_lines(db, [{**_spent_on_rahul(date(2026, 10, 20)), "category_id": cat}])
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        bills = shares.suggestions(s, u)
        best = shares.best_guess(bills)
        assert best is not None and best.mine == -1 and best.mine_paise == 1000_00
        shares.answer(s, u, "share", best)
    with db.session_scope() as s:
        assert shares.unexplained(s) == []
        rahul = people.resolve(s, "", "rahulk01")
        assert store.account_balances(s).get(f"Assets:Receivable:{rahul.key}", 0) == 0
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_payback_answer_is_replayed_by_the_converter(db):
    from pfos.db.ledger_tables import ShareAnswerRow
    from pfos.db.models import Category

    with db.session_scope() as s:
        cat = s.query(Category).filter_by(name="Restaurants", kind="expense").one().id
        s.add(ShareAnswerRow(payment_fp="pay", kind="payback", bill_fp="lunch", amount_paise=1000_00))
    with_lines(db, [{**_spent_on_rahul(date(2026, 10, 20)), "category_id": cat}])
    with db.session_scope() as s:
        assert shares.unexplained(s) == []
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_rent_is_never_a_clear_bill_match(db):
    from pfos.db.models import Category

    with db.session_scope() as s:
        rent = s.query(Category).filter_by(name="Rent & Housing", kind="expense").one().id
    rent_row = dict(
        date=date(2026, 11, 6),
        amount_paise=2000_00,
        direction="out",
        txn_type="expense",
        category_id=rent,
        fingerprint="rent",
        raw_narration="UPI/DR/6/LANDLORD CO/YESB/landlord/x",
    )
    with_lines(db, [rent_row])
    with db.session_scope() as s:
        [u] = shares.unexplained(s)
        bills = shares.suggestions(s, u)
        rent_bill = next(b for b in bills if b.text.startswith("UPI/DR/6"))
        assert rent_bill.ways == 2 and not rent_bill.strong
        assert shares.best_guess(bills).text.startswith("UPI/DR/1/TOIT")  # the dinner, split 3 ways


def _rahul_sent(day, fp):
    return dict(
        date=day,
        amount_paise=700_00,
        direction="in",
        txn_type="lent_repayment",
        counterparty_key="RAHULK",
        counterparty_name="Rahul K",
        fingerprint=fp,
        raw_narration=f"UPI/CR/{fp}/RAHUL K/SBIN/rahulk01/x",
    )


def test_one_card_for_a_friends_payments_with_nothing_to_match(db):
    from pfos.views import inbox

    with_lines(db, [_rahul_sent(date(2027, 3, 1), "p2"), _rahul_sent(date(2027, 5, 1), "p3")])
    with db.session_scope() as s:
        items = inbox.collect(s, [], [], [])
        cards = [i for i in items if i.kind == "shares"]
        assert len(cards) == 1 and len(cards[0].data.payments) == 2  # the Nov one still has the dinner to offer
        assert [i for i in items if i.kind == "share"]
        ids = cards[0].data.entry_ids
        assert inbox.find(s, items, entry=ids[0]) is cards[0]
        for u in [u for u in shares.unexplained(s) if u.entry_id in ids]:
            shares.answer(s, u, "income")
    with db.session_scope() as s:
        assert {u.entry_id for u in shares.unexplained(s)}.isdisjoint(ids)


def test_inbox_cards_for_friends_money_render_and_save(logged_in):
    from pfos.db.session import session_scope

    db = type("Db", (), {"session_scope": staticmethod(session_scope)})
    with_lines(db, [_rahul_sent(date(2027, 3, 1), "p2"), _rahul_sent(date(2027, 5, 1), "p3")])
    page = logged_in.get("/inbox?g=share").text
    assert "Money from friends" in page
    many = logged_in.get("/inbox?p=rahul-k").text  # either card; open the grouped one by its first payment
    with session_scope() as s:
        later = sorted(u.entry_id for u in shares.unexplained(s) if u.date.year == 2027)
    page = logged_in.get(f"/inbox?e={later[0]}").text
    assert "in 2 payments" in page and "Save for ticked payments" in page and many
    r = logged_in.post(
        "/people/shares",
        data={"entry_ids": [str(i) for i in later], "choice": "income", "next": "/inbox"},
        follow_redirects=True,
    )
    assert "Saved 2 payments as gifts / other income" in r.text
    single = logged_in.get("/inbox?g=share").text
    assert "What was it for?" in single and "toit" in single.lower()  # the dinner, the clear bill
