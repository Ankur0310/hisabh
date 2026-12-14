"""An unlink is the owner saying "these two are not one transfer": it must stick. Before, the rows stayed typed
transfer (counted nowhere) and the next import linked or mirrored them again. A card refund is not a bill payment."""

from datetime import date

from sqlalchemy import select
from tests.test_d63_card_payments import _bank_out, _setup

from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.services import transfers as tr

SBM_BILL = "UPI/DR/668605797332/SBM Bank/UTIB/sbmbank681/Bill"


def _row(s, account_id, direction, text, amount=2500_00, txn_type="transfer", day=date(2026, 7, 1)):
    t = Transaction(
        account_id=account_id,
        date=day,
        amount_paise=amount,
        direction=direction,
        txn_type=txn_type,
        raw_narration=text,
        tag_source="builtin_rule",
        review_status="auto_ok",
        import_id=1,  # from a statement (manual two-sided entries can't be unlinked)
    )
    s.add(t)
    s.flush()
    return t


def _other_bank(s, ids):
    return next(a.id for a in s.scalars(select(Account).where(Account.kind == "bank")) if a.id != ids["SBI savings"])


def test_an_unlinked_pair_is_not_linked_again(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        o = _row(s, ids["SBI savings"], "out", "IMPS/own move")
        i = _row(s, _other_bank(s, ids), "in", "IMPS/own move in")
        gid = tr.link(o, i)
        assert tr.unlink(s, gid) == 2
        s.flush()
        for t in (o, i):
            assert (t.transfer_group_id, t.txn_type, t.review_status) == (None, "unclassified", "needs_review")
        assert tr.auto_link(s)["linked"] == 0  # the next import used to link it straight back
        assert o.transfer_group_id is None
        sure, maybe = tr.find_pairs(s)
        assert (o, i) in maybe  # still offered, for the owner to confirm if they change their mind


def test_an_unlinked_card_mirror_is_not_made_again(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        bank = _bank_out(s, ids, date(2026, 11, 16), 12606_35, SBM_BILL)
        tr.sync_card_payments(s)
        tr.unlink(s, bank.transfer_group_id)
        s.flush()
        assert bank.txn_type == "unclassified"
        assert tr.sync_card_payments(s) == 0  # runs on every start: it used to mirror the bill again
        assert bank.transfer_group_id is None


def test_a_card_refund_is_not_linked_to_an_unrelated_payment(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        o = _row(s, ids["SBI savings"], "out", "UPI/DR/8/RANDOM SHOP/x", txn_type="unclassified")
        _row(s, ids["SBM ZET card"], "in", "CREDITED REFUND MERCHANT", txn_type="unclassified")
        assert tr.auto_link(s)["linked"] == 0
        assert o.transfer_group_id is None


def test_a_card_bill_paid_through_cred_still_links(logged_in):
    with session_scope() as s:
        ids = _setup(s)
        o = _row(s, ids["SBI savings"], "out", "UPI/DR/5/CRED/x/pay", txn_type="unclassified")
        _row(s, ids["SBM ZET card"], "in", "PAYMENT RECEIVED THANK YOU", txn_type="unclassified")
        assert tr.auto_link(s)["linked"] == 1
        assert o.transfer_group_id is not None
