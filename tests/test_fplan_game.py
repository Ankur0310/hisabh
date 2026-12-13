"""The freedom game: lives are years, each month is blamed for exactly what it cost, levels come from your money."""

from datetime import date

from tests.test_fplan import _simple

from pfos.services import fplan, fplan_game

TODAY = date(2026, 12, 13)
HELD = {"equity_mf": 1_000_000, "cash": 300_000}


def test_freedom_age_moves_with_money():
    p = _simple()
    free = fplan_game.freedom_age(p, TODAY, HELD, 60)
    assert free is not None and fplan.age_on(p["dob"], TODAY) < free < 60
    richer = fplan_game.freedom_age(p, TODAY, HELD | {"equity_mf": 3_000_000}, 60)
    poorer = fplan_game.freedom_age(p, TODAY, HELD | {"equity_mf": 0}, 60)
    assert poorer > free > richer  # to the month, not whole years
    assert fplan_game.freedom_age(p | {"expenses": [{"name": "x", "monthly": 10_000_000}]}, TODAY, HELD, 60) is None


def test_free_years_hearts_and_what_money_is_worth_in_days():
    p = _simple(retire_age=40, life_age=85)
    months = [
        {"month": "2026-10", "income": 150_000, "expenses": 140_000, "invested": 0},  # 80k over the plan
        {"month": "2026-11", "income": 150_000, "expenses": 60_000, "invested": 50_000},  # as planned
        {
            "month": "2025-12",
            "income": 150_000,
            "expenses": 160_000,
            "invested": 0,
        },  # last year: not this year's hearts
    ]
    months.sort(key=lambda m: m["month"])  # as the app gives them: oldest first
    g = fplan_game.build(p, TODAY, HELD, months, {"fire_number": 5e7})
    assert g["free_at"] and g["free_years"] == round(85 - g["free_at"], 2)
    assert g["ahead"] == round(40 - g["free_at"], 2)
    bad = next(m for m in g["months"] if m["month"] == "2026-10")["months"]
    assert bad > 0 and g["hearts"] == {"total": 10, "left": round(max(0, 10 - bad - 0), 1), "year": 2026}
    tl = g["timeline"]  # the age you'd be free at after each month: before October it was sooner
    assert [x["month"] for x in tl] == ["2025-12", "2026-10", "2026-11"] and tl[-1]["free_at"] == round(g["free_at"], 2)
    assert tl[1]["free_at"] == round(g["free_at"], 2) and tl[0]["free_at"] < tl[1]["free_at"]
    assert g["dream"]["template"] == "hills" and g["level"]["name"] and not g["chosen"]
    assert g["days_per"] > 0 and g["per"] == 10_000  # ₹10,000 more today: free that many days sooner
    assert not g["needs"]


def test_a_bad_month_costs_time_and_a_good_one_wins_it_back():
    p = _simple()
    p["start"] = {"date": "2026-01-01", "values": HELD}
    planned = fplan_game._planned_saving(p, date(2026, 1, 1), "2026-11")
    assert planned == (150_000 * 12 - 60_000 * 12) / 12
    months = [
        {"month": "2026-10", "income": 150_000, "expenses": 140_000, "invested": 0},  # spent 80k more than plan
        {"month": "2026-11", "income": 150_000, "expenses": 30_000, "invested": 50_000},  # saved 30k more
        {"month": "2026-09", "income": 0, "expenses": 0, "invested": 0},  # no statements
    ]
    free = fplan_game.freedom_age(p, TODAY, HELD, 60)
    r = {m["month"]: m for m in fplan_game.months_report(p, date(2026, 1, 1), TODAY, HELD, months, free, 60)}
    assert r["2026-10"]["months"] > 0 and r["2026-11"]["months"] < 0
    assert r["2026-10"]["months"] > -r["2026-11"]["months"]  # 80k over plan costs more than 30k under wins
    assert r["2026-09"]["months"] is None and r["2026-09"]["saved"] is None


def test_levels_and_the_life_the_plan_buys():
    p = _simple(emergency_months=6)
    p["goals"] = [
        {"name": "Home in the hills", "year": 2031, "cost": 5e6},
        {"name": "World trip", "year": 2045, "cost": 1e6},
    ]
    g = fplan_game.build(p, TODAY, HELD, [{"month": "2026-11", "income": 1, "expenses": 50_000, "invested": 0}],
                         {"fire_number": 5e7})  # fmt: skip
    got = {lv["name"]: lv["got"] for lv in g["levels"]}
    assert got["Emergency fund full"] and got["No loans"] and got["₹10 lakh invested"]
    assert not got["Financially free"] and not got["50% of your FIRE number"]
    assert [x["name"] for x in g["life_at"]] == ["Home in the hills"]  # the trip is after 40
    assert g["life_at"][0]["age"] == 36  # born Jan 1996: nearly 36 in 2031


def test_says_what_it_needs():
    p = _simple(dob="")
    p["income"]["monthly"] = 0
    g = fplan_game.build(p, TODAY, HELD, [], {"fire_number": 0})
    assert g["needs"] == ["your date of birth", "your monthly income"]
