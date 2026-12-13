"""The freedom game: lives are years, each month is blamed for exactly what it cost, levels come from your money."""

from datetime import date

from tests.test_fplan import _simple
from tests.test_m4_learning import env  # noqa: F401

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


def test_lives_are_the_years_between_target_and_latest():
    p = _simple(retire_age=40)
    assert fplan_game.latest_age(p) == 50
    assert fplan_game.latest_age(p | {"latest_age": 45}) == 45
    months = [{"month": "2026-11", "income": 150_000, "expenses": 60_000, "invested": 50_000}]
    g = fplan_game.build(p, TODAY, HELD, months, {"fire_number": 5e7})
    assert g["lives"] == 10 and 0 <= g["left"] <= 10 and g["free_at"]
    assert g["left"] == round(max(0, min(10, 50 - g["free_at"])), 2)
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


def test_the_latest_age_is_saved_and_checked(env):
    from fp_workbook import workbook

    c, ids, _ = env
    d = c.post("/api/v1/fplan/import", files={"file": ("plan.xlsx", workbook(), "application/vnd.ms-excel")}).json()
    d2 = c.post("/api/v1/fplan", json={"plan": d["inputs"] | {"latest_age": 55}}).json()
    assert d2["inputs"]["latest_age"] == 55 and d2["game"]["lives"] == 5
    bad = c.post("/api/v1/fplan", json={"plan": d["inputs"] | {"latest_age": 45}})
    assert bad.status_code == 400 and "after the age you want to be free" in bad.text
