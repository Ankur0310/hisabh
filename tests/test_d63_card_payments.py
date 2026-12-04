"""D63: a card bill paid from the bank after the card's last statement reduces the card now; the next
statement replaces the mirror with its own payment row."""

from datetime import date

from sqlalchemy import select

from pfos.db.models import Account, ImportBatch, ImportFile, Transaction
from pfos.db.session import session_scope
from pfos.services import accounts as acct_svc
from pfos.services import transfers as tr
from webcheck import said


def _setup(s):
    acct_svc.create_owner_accounts(s, date(2026, 6, 1))
    ids = {a.name: a.id for a in s.scalars(select(Account))}
    b = ImportBatch(mode="initial", status="committed")
    s.add(b)
    s.flush()
    for name, closing, frm, to in [
        ("SBM ZET card", 12606_35, date(2026, 10, 9), date(2026, 11, 10)),
        ("SBM novio card", 1066_00, date(2026, 10, 1), date(2026, 10, 31)),
    ]:
        s.add(
            ImportFile(
                batch_id=b.id,
                account_id=ids[name],
                original_name=f"{name}.pdf",
                stored_path="x",
                kind="pdf",
                status="committed",
                period_from=frm,
                period_to=to,
                closing_paise=closing,
                opening_paise=0,
                file_hash=name,
            )
        )
        a = s.get(Account, ids[name])
        a.opening_balance_paise, a.opening_date = closing, frm
    s.flush()
    return ids


def _bank_out(s, ids, d, amt, text):
    t = Transaction(
        account_id=ids["SBI savings"],
        date=d,
        amount_paise=amt,
        direction="out",
        txn_type="transfer",
        raw_narration=text,
        tag_source="builtin_rule",
        review_status="auto_ok",
    )
    s.add(t)
    s.flush()
    return t


def test_payment_after_statement_reduces_card(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        _bank_out(s, ids, date(2026, 11, 16), 12606_35, "UPI/DR/668605797332/SBM Bank/UTIB/sbmbank681/Bill")
        _bank_out(s, ids, date(2026, 11, 2), 1066_00, "UPI/DR/667221217581/SBM Bank/AIRP/sbmbank300/Bill")
        _bank_out(s, ids, date(2026, 10, 20), 500_00, "UPI/DR/1/SBM Bank/AIRP/sbmbank300/Bill")  # inside statements
        assert tr.sync_card_payments(s) == 2
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[ids["SBM ZET card"]] == 0 and b[ids["SBM novio card"]] == 0
        assert tr.sync_card_payments(s) == 0  # idempotent
        m = s.scalar(
            select(Transaction).where(
                Transaction.tag_source == "card_mirror", Transaction.account_id == ids["SBM ZET card"]
            )
        )
        assert m.transfer_group_id and "replaced by the next statement" in m.note


def test_next_statement_replaces_mirror(logged_in):
    from pfos.services.imports import _insert_rows  # noqa: F401  (import check)

    with session_scope() as s:
        ids = _setup(s)
        bank = _bank_out(s, ids, date(2026, 11, 16), 12606_35, "UPI/DR/668605797332/SBM Bank/UTIB/sbmbank681/Bill")
        tr.sync_card_payments(s)
        assert tr.drop_card_mirrors(s, ids["SBM ZET card"], date(2026, 11, 11), date(2026, 12, 10)) == 1
        assert bank.transfer_group_id is None
        s.add(
            Transaction(
                account_id=ids["SBM ZET card"],
                date=date(2026, 11, 16),
                amount_paise=12606_35,
                direction="in",
                txn_type="transfer",
                raw_narration="Bill Payment/Bill Due",
                tag_source="builtin_rule",
            )
        )
        s.flush()
        assert tr.auto_link(s)["linked"] == 1
        assert not s.scalar(select(Transaction).where(Transaction.tag_source == "card_mirror"))


def test_unlink_removes_mirror(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        bank = _bank_out(s, ids, date(2026, 11, 16), 12606_35, "UPI/DR/668605797332/SBM Bank/UTIB/sbmbank681/Bill")
        tr.sync_card_payments(s)
        tr.unlink(s, bank.transfer_group_id)
        s.flush()
        assert not s.scalar(select(Transaction).where(Transaction.tag_source == "card_mirror"))
        assert bank.transfer_group_id is None


def test_card_credit_shown_as_credit(logged_in):
    c = logged_in
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        a = s.scalar(select(Account).where(Account.name == "SBI Flipkart card"))
        a.opening_balance_paise = -117_00
        aid = a.id
    row = next(x for x in c.get("/api/v1/accounts/manage").json()["accounts"] if x["id"] == aid)
    assert row["kind"] == "credit_card" and row["balance"] == -117_00  # money the card owes you


def test_ipo_and_us_withdrawal_mirrors(logged_in):
    from pfos.services.investments import sync_platform_money

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ids = {a.name: a.id for a in s.scalars(select(Account))}
        for d, amt, direction, text in [
            (date(2026, 10, 27), 13428_00, "out", "I/DR/630087211584/JIO PLAT/NA/jioplatfor/SEB"),
            (date(2025, 12, 19), 26538_31, "in", "NEFT*IDFB0010201*IDFB5353567 61048*INDMONEY GLOBAL"),
        ]:
            s.add(
                Transaction(
                    account_id=ids["SBI savings"],
                    date=d,
                    amount_paise=amt,
                    direction=direction,
                    txn_type="investment" if direction == "out" else "investment_withdrawal",
                    raw_narration=text,
                    tag_source="builtin_rule",
                )
            )
        s.flush()
        assert sync_platform_money(s) == {"us_withdrawals": 1, "ipo": 1, "bonds": 0}
        assert sync_platform_money(s) == {"us_withdrawals": 0, "ipo": 0, "bonds": 0}
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[ids["INDmoney Indian stocks"]] == 13428_00
        assert b[ids["INDmoney US stocks"]] == -26538_31


def test_investments_page_shows_cost_of_holdings(logged_in):
    from pfos.db.models import InvestmentOrder
    from pfos.services.investments import summary

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ind = s.scalar(select(Account).where(Account.name == "INDmoney Indian stocks"))
        for side, q, amt, d in [
            ("buy", "10", 1000_00, "2026-01-01"),
            ("buy", "10", 2000_00, "2026-02-01"),
            ("sell", "10", 2500_00, "2026-03-01"),
        ]:
            s.add(
                InvestmentOrder(
                    account_id=ind.id,
                    identifier="INE000000001",
                    name="X LTD",
                    side=side,
                    quantity=q,
                    price="0",
                    currency="INR",
                    amount_minor=amt,
                    fees_minor=0,
                    order_ref=d,
                    executed_at=date.fromisoformat(d),
                )
            )
        s.flush()
        it = [i for i in summary(s, acct_svc.balances(s)) if i["account"].id == ind.id][0]
        assert it["cost_held"] == 1500_00 and it["booked"] == 1000_00


def test_bonds_and_mld_account(logged_in):
    from pfos.services.investments import sync_platform_money

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings")).id
        s.add(
            Transaction(
                account_id=sbi,
                date=date(2026, 7, 28),
                amount_paise=99804_00,
                direction="out",
                txn_type="investment",
                raw_narration="UPI/DR/628764565692/ABANS IN/icic/6235053972/UPI",
                tag_source="builtin_rule",
            )
        )
        s.add(
            Transaction(
                account_id=sbi,
                date=date(2025, 12, 1),
                amount_paise=5849_51,
                direction="out",
                txn_type="investment",
                raw_narration="UPI/DR/532845825853/Wintwealth/UTIB/cf1wintwea/Or",
                tag_source="builtin_rule",
            )
        )
        s.flush()
        assert sync_platform_money(s)["bonds"] == 2
    with session_scope() as s:
        b = s.scalar(select(Account).where(Account.source_parser == "bonds_manual"))
        assert b.name == "Bonds & MLDs" and acct_svc.balances(s)[b.id] == 99804_00 + 5849_51


def test_match_platform_value(logged_in):
    c = logged_in
    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ind = s.scalar(select(Account).where(Account.name == "INDmoney Indian stocks"))
        s.add(
            Transaction(
                account_id=ind.id,
                date=date(2026, 5, 1),
                amount_paise=576450_27,
                direction="in",
                txn_type="investment",
                raw_narration="BUY",
                tag_source="builtin_rule",
            )
        )
        aid = ind.id
    r = c.post(f"/accounts/{aid}/reconcile", data={"amount": "5,83,134.71", "on": "2026-11-23"})
    assert "adjustment of" in said(r)
    with session_scope() as s:
        assert acct_svc.balances(s)[aid] == 583134_71
    r = c.post(f"/accounts/{aid}/reconcile", data={"amount": "583134.71", "on": "2026-11-23"})
    assert "Already matches" in said(r)


def test_us_handle_fix_moves_etf_sips_out_of_us(logged_in):
    from pfos import settings_store
    from pfos.services.investments import fix_us_handle, sync_us

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        sbi = s.scalar(select(Account).where(Account.name == "SBI savings")).id
        us = s.scalar(select(Account).where(Account.source_parser == "indmoney_us")).id
        for d, amt, text in [
            (date(2026, 4, 5), 5500_00, "UPI/DR/1/INDmoney/ICIC/indmoney.s/INDM"),
            (date(2025, 9, 21), 40000_00, "UPI/DR/526436357546/FINZOOME/UTIB/indmoney92/Paid"),
        ]:
            s.add(
                Transaction(
                    account_id=sbi,
                    date=d,
                    amount_paise=amt,
                    direction="out",
                    txn_type="investment",
                    raw_narration=text,
                    tag_source="builtin_rule",
                )
            )
        s.flush()
    settings_store.set("us_funding_handle", "indmoney.s")
    with session_scope() as s:
        assert sync_us(s) == 1
    with session_scope() as s:
        assert acct_svc.balances(s)[us] == 5500_00
        assert fix_us_handle(s) == 1
    settings_store.set("us_funding_handle", "finzoome")
    with session_scope() as s:
        assert sync_us(s) == 1
    with session_scope() as s:
        assert acct_svc.balances(s)[us] == 40000_00


def test_booked_gains_make_account_equal_cost_of_holdings_and_us_value(logged_in):
    from pfos import settings_store
    from pfos.db.models import InvestmentOrder
    from pfos.services.investments import sync_booked_gains, sync_us_value

    with session_scope() as s:
        acct_svc.create_owner_accounts(s, date(2026, 6, 1))
        ind = s.scalar(select(Account).where(Account.name == "INDmoney Indian stocks"))
        us = s.scalar(select(Account).where(Account.source_parser == "indmoney_us"))
        for side, q, amt, d in [
            ("buy", "10", 1000_00, "2026-01-01"),
            ("buy", "10", 2000_00, "2026-02-01"),
            ("sell", "10", 2500_00, "2026-03-01"),
        ]:
            s.add(
                InvestmentOrder(
                    account_id=ind.id,
                    identifier="INE000000001",
                    name="X LTD",
                    side=side,
                    quantity=q,
                    price="0",
                    currency="INR",
                    amount_minor=amt,
                    fees_minor=0,
                    order_ref=d,
                    executed_at=date.fromisoformat(d),
                )
            )
            s.add(
                Transaction(
                    account_id=ind.id,
                    date=date.fromisoformat(d),
                    amount_paise=amt,
                    direction="in" if side == "buy" else "out",
                    txn_type="investment" if side == "buy" else "investment_withdrawal",
                    raw_narration=side,
                    tag_source="builtin_rule",
                )
            )
        s.add(
            InvestmentOrder(
                account_id=us.id,
                identifier="NVDA",
                name="NVDA",
                side="buy",
                quantity="1",
                price="0",
                currency="USD",
                amount_minor=1189_00,
                fees_minor=0,
                order_ref="u1",
                executed_at=date(2026, 1, 1),
            )
        )
        ids = (ind.id, us.id)
    settings_store.set("usd_inr_rate", "92")
    with session_scope() as s:
        assert sync_booked_gains(s) == 1
        assert sync_booked_gains(s) == 1  # rebuilt, not duplicated
        sync_us_value(s)
        sync_us_value(s)
    with session_scope() as s:
        b = acct_svc.balances(s)
        assert b[ids[0]] == 1500_00  # cost of the 10 shares still held
        assert b[ids[1]] == 109388_00  # $1,189 × ₹92
        from pfos.db.models import Transaction as T

        auto = {t.id for t in s.scalars(select(T).where(T.tag_source.in_(("booked_gain", "us_value"))))}
    from pfos.db.session import generation

    g = generation()
    with session_scope() as s:  # nothing changed: the rows are left alone (same ids), the data is unchanged
        sync_booked_gains(s)
        sync_us_value(s)
    with session_scope() as s:
        assert {t.id for t in s.scalars(select(T).where(T.tag_source.in_(("booked_gain", "us_value"))))} == auto
    assert generation() == g
    settings_store.set("usd_inr_rate", "95")  # a new rate: the US value row is replaced
    with session_scope() as s:
        sync_us_value(s)
    with session_scope() as s:
        assert acct_svc.balances(s)[ids[1]] == 112955_00  # $1,189 × ₹95
