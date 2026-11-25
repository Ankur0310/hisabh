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
        assert waiting.answer(s, "PAYGATE", "out", "Assets:Invest:Wallet:CoinDCX", "Platform: CoinDCX") == 2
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
    assert page.status_code == 200 and "PAYGATE" in page.text and "Platform: CoinDCX" in page.text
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
