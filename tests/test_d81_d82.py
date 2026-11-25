"""D81: salary-by-NEFT rule, card bills typed as loan repayments become transfers. D82: monthly investing view."""

from datetime import date

from sqlalchemy import select
from tests.test_m4_learning import env  # noqa: F401

from pfos.db.models import Account, Rule, Transaction
from pfos.db.session import session_scope
from pfos.services import investments as inv
from pfos.services.transfers import fix_card_bill_repayments
from pfos.tagging.builtin_rules import classify


def test_neft_salary_from_company_is_not_a_grocery_refund():
    c = classify("NEFT*HSBC0400002*HSBCN2117 1101514*ZEPTO LIMITED*B", "in", 19493800)
    assert c.txn_type == "income" and c.category == "Salary"
    assert classify("UPI/CR/612345/ZEPTO/YESB/zepto.rzp/Refund", "in", 24900).txn_type == "refund"


def test_card_bill_repayment_becomes_transfer(env):
    _c, ids, _cats = env
    with session_scope() as s:
        sbi = ids["SBI savings"]
        s.add(
            Transaction(
                account_id=sbi,
                date=date(2026, 7, 1),
                amount_paise=15290_00,
                direction="out",
                txn_type="borrowed_repayment",
                raw_narration="UPI/DR/618260538960/SBM Bank/UTIB/sbmbank681/Bill",
                counterparty_key="sbmbank681",
                tag_source="owner",
                review_status="reviewed",
            )
        )
        s.add(
            Transaction(
                account_id=sbi,
                date=date(2026, 7, 2),
                amount_paise=3000_00,
                direction="out",
                txn_type="borrowed_repayment",
                raw_narration="UPI/DR/520302877645/ROHAK J/SBIN/rjrohak200/UPI",
                tag_source="owner",
                review_status="reviewed",
            )
        )
        s.add(
            Rule(
                counterparty_key="sbmbank681",
                counterparty_name="SBM Bank",
                direction="out",
                txn_type="borrowed_repayment",
            )
        )
        s.flush()
        r = fix_card_bill_repayments(s)
        assert r["rows"] == 1 and r["rules"] == 1
        types = {
            t.amount_paise: t.txn_type for t in s.scalars(select(Transaction).where(Transaction.account_id == sbi))
        }
        assert types == {15290_00: "transfer", 3000_00: "borrowed_repayment"}  # a real loan repayment stays
        assert fix_card_bill_repayments(s)["rows"] == 0


def test_monthly_flows_per_platform(env, logged_in):
    _c, _ids, _cats = env
    with session_scope() as s:
        mf = s.scalar(select(Account).where(Account.source_parser == "indmoney_mf"))
        st = s.scalar(select(Account).where(Account.source_parser == "indmoney_equity"))
        T = lambda a, d, amt, dr, ty, n="x", src="builtin_rule": Transaction(
            account_id=a.id, date=d, amount_paise=amt, direction=dr, txn_type=ty, raw_narration=n, tag_source=src
        )
        s.add_all(
            [
                T(mf, date(2026, 8, 5), 150000_00, "in", "investment"),
                T(
                    mf,
                    date(2026, 10, 9),
                    134999_99,
                    "out",
                    "investment_withdrawal",
                    "MF sell · PP · sold for ₹132,372.24 (loss ₹2,627.75)",
                ),
                T(st, date(2026, 8, 9), 10000_00, "in", "investment"),
                T(st, date(2026, 9, 9), 5000_00, "out", "investment_withdrawal"),
                T(st, date(2026, 9, 30), 500_00, "in", "income", "Profit booked", "booked_gain"),
            ]
        )
        s.flush()
        f = inv.monthly_flows(s, today=date(2026, 11, 23))
        assert [r["label"] for r in f["rows"]] == ["Aug 26", "Sep 26", "Oct 26", "Nov 26"]
        aug, sep, octo = f["rows"][:3]
        i_mf = [p["id"] for p in f["platforms"]].index(mf.id)
        assert octo["per"][i_mf]["net"] == -132372_24
        assert aug["in"] == 160000_00 and aug["net"] == 160000_00
        assert sep["out"] == 5000_00 and sep["gain"] == 500_00
        assert octo["out"] == 132372_24 and octo["net"] == -132372_24 and octo["gain"] == -2627_75
        assert f["rows"][-1]["partial"]
    page = logged_in.get("/investments").text
    assert "Month by month" in page and "c-invflow" in page and "By platform, all months" in page
