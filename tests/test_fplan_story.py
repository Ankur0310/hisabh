"""This month's story: the freedom game as a short video script, with no amounts, names or accounts in it."""

import re
from datetime import date

from pfos.services import fplan_story

TODAY = date(2026, 12, 13)


def game(free_at, change, **over):
    g = {
        "target": 50.0, "age": 30.9, "free_at": free_at, "needs": [], "days_per": 3.7,
        "months": [{"month": "2026-10", "months": -0.5}, {"month": "2026-11", "months": change}],
        "life_at": [{"name": "Home in the hills", "year": 2031, "age": 36}],
        "levels": [{"name": "No loans", "got": True, "life": "x"},
                   {"name": "₹10 lakh invested", "got": False, "life": "Your money starts earning more."}],
    }  # fmt: skip
    return g | over


def test_a_bad_month_takes_you_back_to_the_room():
    s = fplan_story.build(game(51.5, 24), TODAY)  # this month pushed freedom 2 years later: 49.5 -> 51.5
    assert s["month"] == "2026-11" and s["world"] == 1 and s["moved"] == -1
    text = s["script"]
    assert "cost you 2 years" in text and "Last month you were in a home with a view" in text
    assert "back in your own home" in text and "Next level: ₹10 lakh invested" in text
    assert s["seconds"] == sum(sc["seconds"] for sc in s["scenes"]) and text.count("SCENE ") == len(s["scenes"])


def test_a_good_month_moves_you_up():
    s = fplan_story.build(game(46.5, -8), TODAY)  # 8 months sooner: 47.2 -> 46.5, now 3.5 years ahead
    assert s["world"] == 3 and s["moved"] == 1
    assert "bought you 8 months" in s["script"] and "weekdays by the sea" in s["script"]
    assert "At 36: Home in the hills." in s["script"] and "It's 2042" in s["script"]


def test_a_steady_month_and_no_story_without_a_freedom_age():
    s = fplan_story.build(game(48.0, 0.0), TODAY)
    assert "went to plan" in s["script"] and s["moved"] == 0
    assert fplan_story.build(game(None, 1), TODAY) is None
    assert fplan_story.build(game(48.0, 1, needs=["your date of birth"]), TODAY) is None


def test_no_amounts_from_your_statements():
    s = fplan_story.build(game(51.5, 24), TODAY)
    assert not re.search(r"\d{2},\d{3}|\d{5,}", s["script"])  # only ages and time, no statement amounts
