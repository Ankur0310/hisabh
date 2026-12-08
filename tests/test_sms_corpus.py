"""The SMS reader against bank SMS in many banks' wordings (all invented): every payment found with the right
amount, direction and account digits; nothing that isn't a payment taken for one."""

from datetime import datetime

import pytest

from pfos.sms.parse import parse
from sms_corpus import NOT_PAYMENTS, PAYMENTS

AT = datetime(2026, 12, 7, 12, 0)


@pytest.mark.parametrize(
    ("sender", "text", "expected"), PAYMENTS, ids=[f"{s}-{i}" for i, (s, *_) in enumerate(PAYMENTS)]
)
def test_payment_is_read(sender, text, expected):
    p = parse(sender, text, AT)
    assert p is not None, text
    assert (p.amount_paise / 100, p.direction, p.last4) == expected


@pytest.mark.parametrize(("sender", "text"), NOT_PAYMENTS, ids=[f"{s}-{i}" for i, (s, _) in enumerate(NOT_PAYMENTS)])
def test_not_a_payment(sender, text):
    assert parse(sender, text, AT) is None
