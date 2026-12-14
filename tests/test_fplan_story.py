"""This month's story: one arc from your plot today to the life you wrote. At most one number; no amounts or names."""

import re
from datetime import date

from tests.test_m4_learning import env  # noqa: F401

from pfos.services import fplan_dream, fplan_story

TODAY = date(2026, 12, 13)
DREAM = {"template": "hills", "me": "man", "place_name": "Kasol", "home": "cafe", "name": "Pine Cup", "with": ["partner"],
         "scenery": "hills", "text": "Live music on Fridays."}  # fmt: skip


def game(free_at, change, **over):
    g = {
        "target": 50.0, "age": 30.9, "free_at": free_at, "needs": [], "days_per": 3.7, "dream": DREAM, "progress": 0.3,
        "months": [{"month": m, "months": -1} for m in ("2026-06", "2026-07", "2026-08", "2026-09")]
        + [{"month": "2026-10", "months": -0.5}, {"month": "2026-11", "months": change}],
        "step": {"kind": "category", "category": "Eating out"} if change >= 0.1 else None,
    }  # fmt: skip
    g = g | over
    return g | {"level": fplan_dream.level_of(fplan_dream.points([m["months"] for m in g["months"]]), g["progress"])}


def kinds(s):
    return [x["kind"] for x in s["scenes"]]


def test_one_arc_from_the_plot_to_the_life():
    s = fplan_story.build(game(46.5, -8), TODAY)  # a good month: 10 build points before, 12 after
    assert kinds(s) == ["today", "month", "journey", "life"] and s["mood"] == "good"
    for a, b in zip(s["scenes"], s["scenes"][1:]):  # one continuous shot: each scene starts where the last ended
        assert a["build"][1] == b["build"][0] and a["light"][1] == b["light"][0] and a["age"] == b["before"]
    month, journey, life = s["scenes"][1:]
    assert month["build"] == [2.6, 3.3] and "November was a good month" in month["narration"]
    assert journey["before"] == 30.9 and journey["age"] == 46.5 and journey["build"][1] == 4.0
    assert life["narration"] == "One morning, it's all here. You're 46. Live music on Fridays."
    assert "Pine Cup, their café in Kasol with their partner" in life["visual"]


def test_a_bad_month_dims_and_pauses_without_tearing_down():
    s = fplan_story.build(game(48.0, 24), TODAY)
    assert kinds(s) == ["today", "month", "step", "journey", "life"] and s["mood"] == "bad"
    month, step = s["scenes"][1:3]
    assert month["build"] == [2.4, 2.4] and month["light"] == [1.0, 0.55] and "paused" in month["narration"]
    assert "go easier on Eating out" in step["narration"] and step["light"][1] > month["light"][1]
    assert "Walls and a roof, so far" in s["scenes"][0]["narration"]


def test_steady_and_no_story_without_a_freedom_age():
    assert "went to plan" in fplan_story.build(game(48.0, 0.0), TODAY)["script"]
    assert fplan_story.build(game(None, 1), TODAY) is None
    assert fplan_story.build(game(48.0, 1, needs=["your date of birth"]), TODAY) is None


def test_a_woman_alone_in_goa():
    d = {"template": "custom", "me": "woman", "place_name": "Goa", "home": "house", "with": [], "scenery": "sea"}
    s = fplan_story.build(game(48.0, 1, dream=d), TODAY)
    assert "A woman at their own house in Goa" in s["script"] and "partner" not in s["script"]


def test_at_most_one_number_and_no_amounts():
    for change in (-8, 0.0, 24):
        s = fplan_story.build(game(51.5, change), TODAY)
        said = " ".join(x["narration"] for x in s["scenes"]).replace("Live music on Fridays.", "")
        assert re.findall(r"\d+", said) == ["51"]
        assert not re.search(r"\d{2},\d{3}|\d{5,}", s["script"])


def test_your_life_is_saved_on_its_own(env):
    from fp_workbook import workbook

    c, ids, _ = env
    assert c.post("/api/v1/fplan/dream", json={"dream": {}}).status_code == 409  # no plan yet
    c.post("/api/v1/fplan/import", files={"file": ("plan.xlsx", workbook(), "application/vnd.ms-excel")})
    assert not c.get("/api/v1/fplan").json()["game"]["chosen"]  # the hill station until you choose
    body = {"template": "abroad", "me": "woman", "with": ["kids", "x"], "name": "Salt" * 20, "text": "Sunsets", "x": 1}
    g = c.post("/api/v1/fplan/dream", json={"dream": body}).json()["game"]
    assert g["chosen"] and g["dream"] == {
        "template": "abroad", "me": "woman", "place_name": "Lisbon", "home": "apartment", "name": ("Salt" * 20)[:30],
        "with": ["kids"], "scenery": "city", "text": "Sunsets"}  # fmt: skip
    bad = c.post("/api/v1/fplan/dream", json={"dream": {"template": "moon", "home": "castle"}}).json()["game"]["dream"]
    assert bad["template"] == "hills" and bad["home"] == "cafe"
    assert g["level"]["name"] and g["progress"] >= 0 and g["narration"] and g["narrated_by"] == "ours"
