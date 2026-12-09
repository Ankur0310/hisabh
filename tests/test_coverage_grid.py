"""Which months are in: filled by the days statements cover (a statement to 10 Nov is a third of November),
then days with a bank SMS, the rest missing; the month under way is never missing."""

from datetime import date

from pfos.db.models import Account
from pfos.web.routes.imports import _coverage_grid


def test_cells_fill_by_the_days_covered():
    a = Account(id=1, name="Savings", kind="bank")
    cov = {
        1: {
            "from": date(2026, 9, 1),
            "to": date(2026, 11, 10),
            "ranges": [(date(2026, 9, 1), date(2026, 11, 10))],
            "gaps": [],
        }
    }
    sms = {
        1: {date(2026, 11, 12), date(2026, 11, 13), date(2026, 11, 5), date(2026, 12, 3)}
    }  # 5 Nov is in the statement
    months, rows = _coverage_grid([a], cov, n=5, sms_days=sms, today=date(2026, 12, 10))
    assert [m.month for m in months] == [8, 9, 10, 11, 12]
    aug, sep, oct_, nov, dec = rows[0][1]
    assert aug["state"] == "none"
    assert (sep["state"], sep["stmt"], oct_["state"]) == ("in", 1.0, "in")
    assert nov["state"] == "part"
    assert nov["stmt"] == round(10 / 30, 3) and nov["sms"] == round(2 / 30, 3) and nov["gap"] == round(18 / 30, 3)
    assert "statement for 10 of 30 days" in nov["label"] and "18 days missing" in nov["label"]
    assert dec["state"] == "current" and dec["gap"] == 0 and dec["sms"] == round(1 / 31, 3)
    assert "comes after it ends" in dec["label"]


def test_no_statement_in_a_past_month_is_missing():
    a = Account(id=2, name="Card", kind="credit_card")
    cov = {
        2: {
            "from": date(2026, 1, 1),
            "to": date(2026, 4, 30),
            "ranges": [(date(2026, 1, 1), date(2026, 3, 31))],
            "gaps": [],
        }
    }
    _, rows = _coverage_grid([a], cov, n=3, today=date(2026, 5, 20))
    mar, apr, may = rows[0][1]
    assert mar["state"] == "in" and apr["state"] == "gap" and apr["gap"] == 1.0 and may["state"] == "current"
