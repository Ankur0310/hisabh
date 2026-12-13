"""This month's story: the same life every month, only the age you get there changes. No amounts, names, accounts."""

import re
from datetime import date

from tests.test_m4_learning import env  # noqa: F401

from pfos.services import fplan_story

TODAY = date(2026, 12, 13)
DREAM = {
    "me": "man",
    "partner": True,
    "place": "hills",
    "has": "cafe",
    "name": "Pine Cup",
    "text": "Live music on Fridays.",
}


def game(free_at, change, **over):
    g = {
        "target": 50.0, "age": 30.9, "free_at": free_at, "needs": [], "days_per": 3.7, "dream": DREAM,
        "months": [{"month": "2026-10", "months": -0.5}, {"month": "2026-11", "months": change}],
        "life_at": [{"name": "Home in the hills", "year": 2031, "age": 36}],
    }  # fmt: skip
    return g | over


def test_a_bad_month_ages_you_in_the_same_scene():
    s = fplan_story.build(game(48.0, 24), TODAY)  # this month cost 2 years: 46 -> 48
    assert s["month"] == "2026-11" and s["before"] == 46.0 and s["free_at"] == 48.0
    text = s["script"]
    assert "Pine Cup, your café in the hills" in text and "With your partner beside you." in text
    assert "aged you 2 years" in text and "from 46 to 48" in text and "Live music on Fridays." in text
    assert "A man with his wife at a café called Pine Cup in the hills" in text
    assert s["scenes"][0]["age"] == 48.0 and text.count("SCENE ") == len(s["scenes"])


def test_a_good_month_makes_you_younger():
    s = fplan_story.build(game(46.5, -8), TODAY)
    assert "8 months younger" in s["script"] and "It's 2042" in s["script"]
    assert "At 36: Home in the hills." in s["script"].replace("On the way, at", "At")


def test_steady_and_no_story_without_a_freedom_age():
    assert "went to plan" in fplan_story.build(game(48.0, 0.0), TODAY)["script"]
    assert fplan_story.build(game(None, 1), TODAY) is None
    assert fplan_story.build(game(48.0, 1, needs=["your date of birth"]), TODAY) is None


def test_a_woman_alone_by_the_sea():
    s = fplan_story.build(
        game(48.0, 1, dream={"me": "woman", "partner": False, "place": "beach", "has": "home"}), TODAY
    )
    assert "A woman at their own home by the sea" in s["script"] and "partner" not in s["script"]


def test_no_amounts_from_your_statements():
    s = fplan_story.build(game(51.5, 24), TODAY)
    assert not re.search(r"\d{2},\d{3}|\d{5,}", s["script"])


def test_your_life_is_saved_on_its_own(env):
    from fp_workbook import workbook

    c, ids, _ = env
    assert c.post("/api/v1/fplan/dream", json={"dream": {}}).status_code == 409  # no plan yet
    c.post("/api/v1/fplan/import", files={"file": ("plan.xlsx", workbook(), "application/vnd.ms-excel")})
    d = c.post("/api/v1/fplan/dream", json={"dream": {"me": "woman", "partner": False, "place": "beach",
                                                      "has": "cafe", "name": "Salt" * 20, "text": "Sunsets", "x": 1}})  # fmt: skip
    g = d.json()["game"]
    assert g["dream"] == {"me": "woman", "partner": False, "place": "beach", "has": "cafe", "name": ("Salt" * 20)[:30],
                          "text": "Sunsets"}  # fmt: skip
    bad = c.post("/api/v1/fplan/dream", json={"dream": {"place": "moon", "has": "castle"}}).json()["game"]["dream"]
    assert bad["place"] == "hills" and bad["has"] == "cafe"
