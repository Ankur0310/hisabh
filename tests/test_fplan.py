"""Financial plan: the adviser sheet's maths, reading an adviser's Excel, the page, and the progress score.
Every person and number is invented."""

from datetime import date

import pytest
from tests.test_m4_learning import SEP, env, imp, statement  # noqa: F401

from fp_workbook import workbook
from pfos.importers import fp_excel
from pfos.services import fplan, fplan_track


def test_sip_maths_matches_excel():
    # Excel: -FV(12%/12, 12, 10000, 0, 1) = 128,093.28
    assert fplan.fv_sip(10_000, 0.12) == pytest.approx(128_093.28, abs=0.01)
    assert fplan.sip_for(fplan.fv_sip(5_000, 0.10, 60), 0.10, 60) == pytest.approx(5_000)


def _simple(**over):
    p = fplan.defaults()
    p.update(dob="1996-01-01", retire_age=40, life_age=70)
    p["classes"]["equity_mf"].update(current=1_000_000, sip=50_000, step_up=0.0, return_=0)
    p["classes"]["equity_mf"]["return"] = 0.12
    p["income"]["monthly"] = 150_000
    p["expenses"] = [{"name": "Living", "monthly": 60_000, "inflation": 0.06}]
    p.update(over)
    return p


def test_projection_grows_pays_and_finds_the_fire_number():
    p = _simple()
    start = date(2026, 1, 1)
    r = fplan.project(p, start, {"equity_mf": 1_000_000, "cash": 0})
    first = r["rows"][1]
    assert first["by_class"]["equity_mf"] == round(1_000_000 * 1.12 + fplan.fv_sip(50_000, 0.12))
    assert first["by_class"]["cash"] == 150_000 * 12 - 60_000 * 12 - 50_000 * 12  # what's left stays in the bank
    assert r["retire_in"] == 10 and r["rows"][10]["phase"] == "work" and r["rows"][11]["phase"] == "retired"
    # FIRE number: expenses at 40 (grown 10 years, +10% margin), growing 6% a year for 30 years, at 8%
    spend = 60_000 * 12 * 1.06**10 * 1.1
    want = sum(spend * 1.06**k / 1.08**k for k in range(30))
    assert r["fire_number"] == pytest.approx(want, rel=1e-6)
    assert r["at_retire"] > 0 and r["runs_out_age"] is None if r["at_retire"] >= want else True


def test_a_plan_that_runs_out_says_when():
    p = _simple()
    p["classes"]["equity_mf"].update(current=0, sip=0)
    p["income"]["monthly"] = 0
    r = fplan.project(p, date(2026, 1, 1), {"cash": 500_000})
    assert r["runs_out_age"] is not None and r["gap"] > 0 and r["extra_sip"] > 0
    assert r["short_year"] == 2026  # spends more than comes in from the first year


def test_goals_inflate_and_repeat():
    p = _simple(goals=[{"name": "Trip", "year": 2027, "cost": 100_000, "inflation": 0.06, "every": 2, "until": 2031}])
    due = fplan.goal_amounts(p, 2026, 2040)
    assert sorted(due) == [2027, 2029, 2031]
    assert due[2029][0][1] == pytest.approx(100_000 * 1.06**3)
    table = fplan.goal_table(p, date(2026, 1, 1))
    assert table[0]["inflated"] == round(100_000 * 1.06) and table[0]["sip"] > 0


def test_adviser_excel_is_read():
    p = fp_excel.read(workbook(), "plan.xlsx")
    assert (p["dob"], p["retire_age"], p["life_age"]) == ("1994-01-01", 50, 90)
    assert p["income"] == {"monthly": 150_000, "growth": 0.07, "bonus_yearly": 200_000}
    assert [g["name"] for g in p["goals"]] == ["Child's college", "Car", "Holiday"]  # "Retirement" is no goal
    assert p["goals"][2]["every"] == 2
    assert sum(e["monthly"] for e in p["expenses"]) == 80_000
    c = p["classes"]
    assert (c["equity_mf"]["current"], c["equity_mf"]["sip"], c["equity_mf"]["step_up"]) == (900_000, 30_000, 0.08)
    assert c["equity_mf"]["return"] == 0.11 and c["gold"]["return"] == 0.07
    assert (c["debt"]["current"], c["debt"]["sip"]) == (400_000, 3_600)
    assert (c["direct_equity"]["sip"], c["gold"]["sip"]) == (10_000, 5_000)
    assert p["insurance"] == {"life_cover": 10_000_000, "health_cover": 1_000_000}
    assert (p["post"]["return"], p["post"]["inflation"]) == (0.075, 0.06)


def test_not_a_plan():
    with pytest.raises(fp_excel.NotAPlan):
        fp_excel.read(b"not excel")


def test_plan_page_import_edit_and_score(env):
    c, ids, _ = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    assert c.get("/api/v1/fplan").json()["empty"]
    r = c.post("/api/v1/fplan/import", files={"file": ("plan.xlsx", workbook(), "application/vnd.ms-excel")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert not d["empty"] and d["inputs"]["retire_age"] == 50
    assert d["start"] == date.today().isoformat()
    assert d["plan"]["fire_number"] > 0 and d["plan"]["rows"][0]["total"] == 1_920_000
    sc = d["score"]
    assert 300 <= sc["score"] <= 900 and [p["key"] for p in sc["parts"]] == [
        "saving", "goals", "safety", "budgets", "investments"]  # fmt: skip
    assert all(p["detail"] and p["tip"] for p in sc["parts"])
    assert d["score_history"] == {f"{date.today():%Y-%m}": sc["score"]}
    g = d["game"]  # the freedom game: free years, hearts, the age you'd be free at kept month by month
    assert g["target"] == 50 and g["hearts"]["total"] == 10 and len(g["months"]) == 12
    assert g["history"] == ({f"{date.today():%Y-%m}": g["free_at"]} if g["free_at"] else {})
    assert d["years"] and d["years"][-1]["year"] == date.today().year

    # change the plan: retire later; the start stays where the plan began
    plan = d["inputs"] | {"retire_age": 55}
    plan["outside"] = {"debt": 400_000}  # EPF isn't in the app
    d2 = c.post("/api/v1/fplan", json={"plan": plan}).json()
    assert d2["inputs"]["retire_age"] == 55 and d2["start"] == d["start"]
    assert d2["actual"]["by_class"]["debt"] == 400_000
    bad = c.post("/api/v1/fplan", json={"plan": plan | {"retire_age": 95, "life_age": 90}})
    assert bad.status_code == 400

    bad = c.post("/api/v1/fplan/import", files={"file": ("x.xlsx", b"nope", "application/vnd.ms-excel")})
    assert bad.status_code == 400


def test_a_first_plan_from_the_apps_numbers(env):
    c, ids, _ = env
    imp(c, "initial", ids["SBI savings"], "sep.csv", statement(SEP)[0])
    d = c.post("/api/v1/fplan/from-app").json()
    assert not d["empty"] and d["inputs"]["classes"]["cash"]["current"] > 0


def test_accounts_count_as_their_kind():
    from pfos.db.models import Account

    p = fplan.defaults()
    assert (
        fplan_track.class_of(Account(name="Zerodha", kind="investment", asset_class="in_stocks"), p) == "direct_equity"
    )
    assert fplan_track.class_of(Account(name="HDFC", kind="bank", asset_class=""), p) == "cash"
    a = Account(id=7, name="Gold app", kind="investment", asset_class="")
    assert fplan_track.class_of(a, p) == "gold"
    assert fplan_track.class_of(a, p | {"accounts": {"7": "none"}}) is None


def test_start_page_opens_whatever_the_settings_hold(env):
    from pfos import settings_store

    c, ids, _ = env
    settings_store.set("owner_facts", '["Rent is paid to the landlord on the 1st"]')  # notes, a list
    settings_store.set("financial_plan", '{"dob": "1994-01-01", "retire_age": 45}')
    d = c.get("/api/v1/fplan").json()
    assert d["empty"] and d["suggested"]["dob"] == "1994-01-01"
    settings_store.set("financial_plan", "[1, 2]")
    assert c.get("/api/v1/fplan").status_code == 200
