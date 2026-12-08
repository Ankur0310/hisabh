"""Bank SMS become lines on the account they name, until the statement arrives and takes their place.
All messages are invented."""

from datetime import datetime

from sqlalchemy import select
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from pfos.db.models import Account, Transaction
from pfos.db.session import session_scope
from pfos.sms import capture
from webcheck import answer


def _ms(y, mo, d, h=12):
    return int(datetime(y, mo, d, h).timestamp() * 1000)


SWIGGY = {
    "sender": "AD-SBIUPI",
    "body": "Dear UPI user A/C X7710 debited by 436.0 on date 05Oct26 trf to SWIGGY Refno 600000000801. "
    "If not u? call 1800111109. -SBI",
    "at": _ms(2026, 10, 5),
}
FRIEND = {
    "sender": "BZ-SBIINB",
    "body": "Dear SBI User, your A/c X7710-credited by Rs.2000 on 06Oct26 transfer from KAVYA RAO "
    "Ref No 600000000802 -SBI",
    "at": _ms(2026, 10, 6),
}


def _setup(c, ids):
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])  # history up to September
    with session_scope() as s:
        s.get(Account, ids["SBI savings"]).last4 = "7710"


def _sms_lines(s):
    return list(s.scalars(select(Transaction).where(Transaction.fingerprint.like("sms:%"))))


def test_payments_in_sms_become_lines_once(env):
    c, ids, _ = env
    _setup(c, ids)
    otp = {
        "sender": "AD-SBIUPI",
        "body": "123456 is your OTP for Rs.500 on A/C X7710. Do not share.",
        "at": _ms(2026, 10, 7),
    }
    other = {**SWIGGY, "body": SWIGGY["body"].replace("X7710", "X9999"), "at": _ms(2026, 10, 8)}
    with session_scope() as s:
        r = capture.take(s, [SWIGGY, FRIEND, otp, other])
    assert (r.added, r.not_payment, r.no_account) == (2, 1, 1)
    with session_scope() as s:
        lines = {t.direction: t for t in _sms_lines(s)}
        out = lines["out"]
        assert (out.account_id, out.amount_paise, out.date.isoformat()) == (ids["SBI savings"], 436_00, "2026-10-05")
        assert out.counterparty_key == "SWIGGY" and out.reference == "600000000801" and out.import_id is None
        assert out.note.startswith("From SMS (AD-SBIUPI)")
        assert lines["in"].counterparty_name.upper().startswith("KAVYA RAO")
        st = capture.state(s)
        assert st["lines"] == 2 and st["noAccount"][0]["digits"] == "9999" and st["lastRead"] == other["at"]
    with session_scope() as s:
        again = capture.take(s, [SWIGGY, FRIEND])
    assert (again.added, again.seen) == (0, 2)  # read again (the app opened twice): nothing doubles


def test_an_sms_already_on_a_statement_is_skipped(env):
    c, ids, _ = env
    _setup(c, ids)
    old = {
        "sender": "AD-SBIUPI",
        "body": "Dear UPI user A/C X7710 debited by 6000.0 on date 06Sep26 trf to NEHA S Refno 600000000003. -SBI",
        "at": _ms(2026, 9, 6),
    }
    with session_scope() as s:
        r = capture.take(s, [old])
    assert (r.added, r.on_statement) == (0, 1)


def test_the_statement_row_takes_the_sms_lines_place_and_keeps_your_answer(env):
    c, ids, cats = env
    _setup(c, ids)
    with session_scope() as s:
        capture.take(s, [SWIGGY, FRIEND])
        sms_out = next(t.id for t in _sms_lines(s) if t.direction == "out")
    answer(c, sms_out, f"expense|{cats['Food Delivery']}")  # you sorted it on the phone, before the statement
    with session_scope() as s:
        sms_out = next(t.id for t in _sms_lines(s) if t.direction == "out")  # the editor saves it as a new line
        assert s.get(Transaction, sms_out).tag_source == "manual"
    october = [
        ("05/10/2026", "UPI/DR/600000000801/SWIGGY LIMITED/YESB/swiggy@yesbank/UPI", 436.0, 0),
        ("06/10/2026", "UPI/CR/600000000802/KAVYA RAO/HDFC/kavya.rao@okaxis/UPI", 0, 2000.0),
        ("06/10/2026", "UPI/DR/600000000999/SWIGGY LIMITED/YESB/swiggy@yesbank/UPI", 436.0, 0),
    ]
    data, _ = statement(october, opening=statement(SEP)[1])
    imp(c, "monthly", ids["SBI savings"], "oct.csv", data)
    with session_scope() as s:
        assert _sms_lines(s) == []  # both SMS lines gave way to their statement rows
        rows = list(s.scalars(select(Transaction).where(Transaction.date >= datetime(2026, 10, 1).date())))
        assert len(rows) == 3  # the second Swiggy payment (another reference) is its own line, not a merge
        mine = next(t for t in rows if "600000000801" in t.raw_narration)
        assert (mine.category_id, mine.tag_source, mine.import_id is not None) == (
            cats["Food Delivery"],
            "manual",
            True,
        )
        assert mine.note.startswith("Answered on its SMS")


def test_an_sms_line_without_a_matching_statement_row_stays(env):
    c, ids, _ = env
    _setup(c, ids)
    with session_scope() as s:
        capture.take(s, [SWIGGY])
    data, _ = statement([("10/10/2026", "UPI/DR/600000000900/CHAI POINT/YESB/chai@ybl/UPI", 120.0, 0)],
                        opening=statement(SEP)[1])  # fmt: skip
    imp(c, "monthly", ids["SBI savings"], "oct.csv", data)
    with session_scope() as s:
        assert [t.amount_paise for t in _sms_lines(s)] == [436_00]


class FakePhone:
    """Stands in for SmsReader.java: permission, Android's question, and the inbox."""

    def __init__(self, inbox):
        self.inbox, self.allowed, self.asked = inbox, False, 0

    def hasPermission(self):  # noqa: N802 - the Java method's name
        return self.allowed

    def ask(self):
        self.asked += 1

    def read(self, since_ms, limit):
        import json

        return json.dumps([m for m in self.inbox if m["at"] > since_ms][:limit])


def test_turn_on_ask_and_read_on_the_phone(env, monkeypatch):
    from pfos import config
    from pfos.sms import android

    c, ids, _ = env
    _setup(c, ids)
    phone = FakePhone([SWIGGY, FRIEND])
    monkeypatch.setattr(config, "DEVICE", "phone")
    monkeypatch.setattr(android, "_reader", lambda: phone)
    monkeypatch.setattr(android, "since", lambda last: last or _ms(2026, 10, 1))
    st = c.get("/api/v1/sms").json()
    assert (st["available"], st["on"], st["permission"]) == (True, False, False)
    assert c.post("/api/v1/sms/read").json()["added"] == 0  # off: nothing is read
    st = c.post("/api/v1/sms/on", json={"on": True}).json()
    assert st["on"] and phone.asked == 1  # Android's own question
    phone.allowed = True
    r = c.post("/api/v1/sms/read").json()
    assert (r["added"], r["read"], r["lines"]) == (2, 2, 2)
    assert c.post("/api/v1/sms/read").json()["added"] == 0  # read again: nothing doubles
    out = c.get("/api/v1/transactions", params={"start": "2026-10-01", "end": "2026-10-31"}).json()["transactions"]
    assert {x["amount"] for x in out} == {436, 2000} and all(x["fromSms"] for x in out)


def test_not_on_a_laptop(env):
    c, _, _ = env
    st = c.get("/api/v1/sms").json()
    assert st["available"] is False and c.post("/api/v1/sms/read").json()["added"] == 0


def test_money_marks_sms_lines(env):
    c, ids, _ = env
    _setup(c, ids)
    with session_scope() as s:
        capture.take(s, [SWIGGY])
    code = next(a["id"] for a in c.get("/api/v1/money/accounts").json()["accounts"] if a["name"] == "SBI savings")
    lines = c.get(f"/api/v1/money/accounts/{code}/lines").json()["lines"]
    assert [x["amount"] for x in lines if x["fromSms"]] == [436]
    assert not any(x["fromSms"] for x in lines if x["date"] < "2026-10-01")


def test_digits_filled_in_later_still_count(env, monkeypatch):
    from pfos import config
    from pfos.sms import android

    c, ids, _ = env
    _setup(c, ids)
    with session_scope() as s:
        s.get(Account, ids["SBI savings"]).last4 = ""
    phone = FakePhone([SWIGGY])
    phone.allowed = True
    monkeypatch.setattr(config, "DEVICE", "phone")
    monkeypatch.setattr(android, "_reader", lambda: phone)
    monkeypatch.setattr(android, "since", lambda last: _ms(2026, 10, 1))
    c.post("/api/v1/sms/on", json={"on": True})
    first = c.post("/api/v1/sms/read").json()
    assert (first["added"], first["read"], first["missingAccount"]) == (0, 1, 1)  # no account has these digits yet
    with session_scope() as s:
        s.get(Account, ids["SBI savings"]).last4 = "7710"
    assert c.post("/api/v1/sms/read").json()["added"] == 1  # the same SMS, read again, now has its account


def test_one_odd_sms_does_not_stop_the_rest(env):
    c, ids, _ = env
    _setup(c, ids)
    odd = {"sender": "AD-SBIUPI", "body": SWIGGY["body"], "at": "not a time"}
    with session_scope() as s:
        r = capture.take(s, [odd, FRIEND])
    assert (r.added, r.unreadable) == (1, 1) and r.error.startswith("ValueError")


def test_sms_that_mention_money_but_were_not_added_are_listed(env):
    c, ids, _ = env
    _setup(c, ids)
    promo = {"sender": "AD-SWIGGY", "body": "Get 50% off up to Rs 100 on your next order! Offer ends Sunday.",
             "at": _ms(2026, 10, 7)}  # fmt: skip
    hello = {"sender": "AD-SOMEAPP", "body": "Your parcel is out for delivery.", "at": _ms(2026, 10, 7, 13)}
    other = {**SWIGGY, "body": SWIGGY["body"].replace("X7710", "X9999"), "at": _ms(2026, 10, 8)}
    with session_scope() as s:
        r = capture.take(s, [SWIGGY, promo, hello, other])
    why = {m["sender"] + "|" + m["why"] for m in r.skipped}
    assert why == {"AD-SWIGGY|Not read as a payment", "AD-SBIUPI|No account ending 9999"}  # no money: not listed
