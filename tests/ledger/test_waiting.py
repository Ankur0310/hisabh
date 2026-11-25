"""Answering a waiting payee: rule saved, entries reversed and re-posted, balances and parity intact."""

from datetime import date

from sqlalchemy import func, select

from pfos.db.ledger_tables import EntryRow, PostingRow, RoutingRuleRow
from pfos.db.models import Account, Transaction
from pfos.legacy import v0
from pfos.match import waiting
from pfos.store import ledger as store

D = date(2026, 11, 1)


def seed(s):
    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=50000_00, opening_date=D)
    s.add(sbi)
    s.flush()
    for day, amt in ((2, 5000_00), (9, 2500_00)):
        s.add(
            Transaction(
                account_id=sbi.id,
                date=date(2026, 11, day),
                amount_paise=amt,
                direction="out",
                txn_type="investment",
                counterparty_key="PAYGATE",
                raw_narration="UPI/DR/1/PAYGATE/x",
            )
        )
    s.add(
        Transaction(
            account_id=sbi.id,
            date=D,
            amount_paise=700_00,
            direction="out",
            txn_type="transfer",
            counterparty_key="SOMEONE",
            raw_narration="IMPS/1/SOMEONE",
        )
    )


def converted(db):
    with db.session_scope() as s:
        seed(s)
    with db.session_scope() as s:
        v0.convert(s)


def test_waiting_groups_by_payee_biggest_first(db):
    converted(db)
    with db.session_scope() as s:
        groups = waiting.waiting_groups(s)
        assert [(g.key, len(g.entry_ids), g.total_paise) for g in groups] == [
            ("PAYGATE", 2, 7500_00),
            ("SOMEONE", 1, 700_00),
        ]
        assert "investment, platform not recognised" == groups[0].reason
        codes = [o.code for o in waiting.options(s, groups[0])]
        assert "Assets:Invest:Wallet:CoinDCX" in codes and "Assets:OtherAccounts" in codes


def test_answer_reverses_reposts_and_remembers(db):
    converted(db)
    with db.session_scope() as s:
        n_entries = s.scalar(select(func.count()).select_from(EntryRow))
        assert waiting.answer(s, "PAYGATE", "out", "Assets:Invest:Wallet:CoinDCX", "CoinDCX") == {"moved": 2}
    with db.session_scope() as s:
        b = store.account_balances(s)
        assert b["Assets:Invest:Wallet:CoinDCX"] == 7500_00
        assert b.get("Assets:Clearing:Unmatched") == 700_00  # only SOMEONE still waits
        assert s.scalar(select(func.count()).select_from(EntryRow)) == n_entries + 4  # 2 reversals + 2 corrected
        assert store.unbalanced_entries(s) == []
        assert all(p.ok for p in v0.parity(s))
        assert [g.key for g in waiting.waiting_groups(s)] == ["SOMEONE"]
        assert waiting.rule_for(s, "PAYGATE", "out") == "Assets:Invest:Wallet:CoinDCX"
        # each statement line still proves exactly one live posting
        linked = s.scalars(select(PostingRow.statement_line_id).where(PostingRow.statement_line_id.is_not(None))).all()
        assert len(linked) == len(set(linked))


def test_remembered_answer_is_used_by_the_next_conversion(db):
    with db.session_scope() as s:
        seed(s)
        s.add(
            RoutingRuleRow(
                counterparty_key="PAYGATE", direction="out", target_code="Assets:Invest:Wallet:CoinDCX", label="CoinDCX"
            )
        )
    with db.session_scope() as s:
        rep = v0.convert(s)
        assert rep.by_route["your rule"] == 2
        assert store.account_balances(s)["Assets:Invest:Wallet:CoinDCX"] == 7500_00


def test_waiting_page_lists_and_answers(logged_in):
    from pfos.db.session import session_scope

    with session_scope() as s:
        seed(s)
    with session_scope() as s:
        v0.convert(s)
    page = logged_in.get("/ledger/waiting")
    assert page.status_code == 200 and "PAYGATE" in page.text and "CoinDCX (top-up or withdrawal)" in page.text
    assert "View all 2 row(s)" in page.text and 'optgroup label="Investment platforms"' in page.text
    r = logged_in.post(
        "/ledger/waiting",
        data={
            "key": "PAYGATE",
            "direction": "out",
            "target": "Assets:Invest:Wallet:CoinDCX",
            "label": "Platform: CoinDCX",
            "remember": "1",
        },
        follow_redirects=True,
    )
    assert r.status_code == 200 and "2 row(s) moved" in r.text
    assert "PAYGATE" not in r.text.split("Rows waiting")[1]


def seed_transfer(s, kotak_first=date(2026, 1, 1)):
    """SBI sends Rs 1,32,000 to Kotak; V0 never linked the two lines, both wait in clearing."""
    from pfos.db.models import ImportBatch, ImportFile

    sbi = Account(name="SBI savings", kind="bank", opening_balance_paise=200000_00, opening_date=date(2026, 1, 1))
    kotak = Account(name="Kotak savings", kind="bank", opening_date=date(2026, 1, 1))
    s.add_all([sbi, kotak])
    s.flush()
    batch = ImportBatch(mode="initial", status="committed")
    s.add(batch)
    s.flush()
    s.add(
        ImportFile(
            batch_id=batch.id,
            account_id=kotak.id,
            original_name="k.pdf",
            stored_path="",
            file_hash="k" * 64,
            kind="pdf",
            status="committed",
            period_from=kotak_first,
            period_to=date(2026, 11, 30),
        )
    )
    s.add(
        Transaction(
            account_id=sbi.id,
            date=date(2026, 11, 10),
            amount_paise=132000_00,
            direction="out",
            txn_type="transfer",
            counterparty_key="SELFKOTAK",
            raw_narration="IMPS/1/SELF/KKBK",
        )
    )
    s.add(
        Transaction(
            account_id=kotak.id,
            date=date(2026, 11, 11),
            amount_paise=132000_00,
            direction="in",
            txn_type="transfer",
            counterparty_key="SELFSBI",
            raw_narration="IMPS/1/SELF/SBIN",
        )
    )


def test_transfer_to_my_account_joins_both_lines_into_one_entry(db):
    with db.session_scope() as s:
        seed_transfer(s)
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        done = waiting.answer(
            s, "SELFKOTAK", "out", "transfer:Assets:Bank:Kotak savings", "Transfer to my Kotak savings"
        )
        assert done == {"joined": 1}
    with db.session_scope() as s:
        assert waiting.waiting_groups(s) == []  # the Kotak side was waiting too, and is now joined
        b = store.account_balances(s)
        assert b.get("Assets:Clearing:Unmatched", 0) == 0 and not any(k.startswith("Assets:InTransit") for k in b)
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_transfer_before_the_other_accounts_statements_is_history(db):
    with db.session_scope() as s:
        seed_transfer(s, kotak_first=date(2026, 12, 1))  # Kotak statements start after the transfer
        kotak_row = s.query(Transaction).filter_by(counterparty_key="SELFSBI").one()
        s.delete(kotak_row)
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        assert waiting.answer(s, "SELFKOTAK", "out", "transfer:Assets:Bank:Kotak savings") == {"history": 1}
        assert store.account_balances(s)["Equity:History:BeforeBankStatements"] == 132000_00


def test_transfer_whose_other_line_is_missing_is_in_transit_not_posted_to_the_account(db):
    with db.session_scope() as s:
        seed_transfer(s)
        s.delete(s.query(Transaction).filter_by(counterparty_key="SELFSBI").one())
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        assert waiting.answer(s, "SELFKOTAK", "out", "transfer:Assets:Bank:Kotak savings") == {"in transit": 1}
        b = store.account_balances(s)
        assert b["Assets:InTransit:Kotak savings"] == 132000_00
        assert all(p.ok for p in v0.parity(s))  # Kotak's balance untouched: no double count


def test_answering_only_ticked_rows_does_not_make_a_rule(db):
    converted(db)
    with db.session_scope() as s:
        first = waiting.waiting_groups(s)[0]
        done = waiting.answer(s, "PAYGATE", "out", "Assets:Invest:Wallet:CoinDCX", entry_ids=[first.entry_ids[0]])
        assert done == {"moved": 1}
        assert waiting.rule_for(s, "PAYGATE", "out") is None
        assert len(waiting.waiting_groups(s)[0].rows) == 1


def test_remembered_transfer_rule_is_joined_on_rebuild(db):
    with db.session_scope() as s:
        seed_transfer(s)
        s.add(
            RoutingRuleRow(
                counterparty_key="SELFKOTAK", direction="out", target_code="transfer:Assets:Bank:Kotak savings"
            )
        )
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        assert waiting.waiting_groups(s) == []
        assert all(p.ok for p in v0.parity(s)) and store.unbalanced_entries(s) == []


def test_options_are_grouped_and_offer_my_other_accounts(db):
    with db.session_scope() as s:
        seed_transfer(s)
    with db.session_scope() as s:
        v0.convert(s)
    with db.session_scope() as s:
        g = next(g for g in waiting.waiting_groups(s) if g.key == "SELFKOTAK")
        opts = waiting.options(s, g)
        mine = [o for o in opts if o.group == "My accounts in the app"]
        assert any(o.code == "transfer:Assets:Bank:Kotak savings" for o in mine)
        assert not any("SBI savings" in o.label for o in mine)  # not to the same account
        assert any(
            o.group == "Spending: Food & Dining" and o.label == "Restaurants" for o in opts
        )  # sub-category under its category
