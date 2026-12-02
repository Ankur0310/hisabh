"""L5: series found in invented lines (weekend drift, a skipped month, two series to one person, habits)."""

from datetime import date, timedelta

from pfos.parakh.l5_recurring import Obs, find_series

_n = iter(range(1, 10_000))


def line(key, day, rupees, direction="out", kind="person", name=""):
    return Obs(next(_n), key, name or key.title(), kind, direction, day, rupees * 100, 1)


def monthly(key, days, rupees, **kw):
    """days: (year, month, day) triples"""
    return [line(key, date(y, m, d), rupees, **kw) for y, m, d in days]


def test_rent_with_weekend_drift_is_one_monthly_series():
    rent = monthly("RAMESH", [(2026, m, d) for m, d in zip(range(1, 9), (5, 3, 6, 4, 2, 5, 7, 4))], 18000)
    [s] = find_series(rent)
    assert (s.frequency, s.count, s.usual_paise, s.exact) == ("monthly", 8, 1800000, True)
    assert s.suggests[0] == "housing.rent"
    assert s.describe() == "₹18,000 to Ramesh around the 4th of each month, 8 times"


def test_a_skipped_month_still_fits():
    days = [(2026, m, 10) for m in (1, 2, 3, 5, 6, 7)]  # April missing
    [s] = find_series(monthly("SITA", days, 3000))
    assert s.frequency == "monthly" and s.count == 6


def test_one_person_two_series_and_a_one_off():
    rent = monthly("RAMESH", [(2026, m, 5) for m in range(1, 7)], 18000)
    help_ = monthly("RAMESH", [(2026, m, 28) for m in range(1, 7)], 4000)
    one_off = [line("RAMESH", date(2026, 3, 17), 500)]
    found = find_series(rent + help_ + one_off)
    assert [(s.usual_paise, s.count) for s in found] == [(1800000, 6), (400000, 6)]
    assert all(500_00 not in [o.amount_paise for o in s.lines] for s in found)


def test_amount_drift_within_ten_percent():
    amounts = (2450, 2380, 2600, 2510, 2490)
    lines = [line("ELEC", date(2026, m, 12), a, kind="business") for m, a in zip(range(1, 6), amounts)]
    [s] = find_series(lines)
    assert not s.exact and s.suggests[0] == "bills.other"
    assert s.describe().startswith("about ₹2,490 to Elec around the 12th")


def test_weekly_and_salary():
    start = date(2026, 3, 2)  # a Monday
    weekly = [line("CRYPTOX", start + timedelta(days=7 * i), 1000, kind="business") for i in range(6)]
    pay = monthly("ACME", [(2026, m, d) for m, d in zip(range(1, 6), (31, 28, 31, 30, 29))], 90000, direction="in",
                  kind="business")  # fmt: skip
    pay[0] = line("ACME", date(2026, 1, 30), 90000, direction="in", kind="business")
    found = {s.key: s for s in find_series(weekly + pay)}
    assert found["CRYPTOX"].frequency == "weekly" and found["CRYPTOX"].suggests == ("invest.mutual_fund",)
    assert found["ACME"].frequency == "monthly" and found["ACME"].suggests == ("income.salary",)
    assert found["ACME"].choices[0][0] == "income.salary"


def test_habits_and_irregular_payments_are_not_series():
    swiggy = [line("SWIGGY", date(2026, 1, 1) + timedelta(days=d), 300 + d % 3 * 20, kind="business")
              for d in range(0, 120, 2)]  # fmt: skip
    odd = [line("FRIEND", date(2026, 1, d), 1000) for d in (3, 9, 30)] + [line("FRIEND", date(2026, 3, 2), 1000)]
    drifting = monthly("DRIFT", [(2026, 1, 2), (2026, 2, 18), (2026, 3, 9), (2026, 4, 27)], 5000)
    assert find_series(swiggy + odd + drifting) == []


def test_needs_three_lines():
    assert find_series(monthly("TWO", [(2026, 1, 5), (2026, 2, 5)], 5000)) == []
