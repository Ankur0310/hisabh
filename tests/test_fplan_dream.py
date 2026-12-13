"""Dream life: templates, levels from code, a step after a bad month, and a local AI that may not invent numbers."""

import pytest

from pfos.services import fplan_dream as D
from pfos.tagging import ai


def test_templates_and_the_first_version_are_read():
    assert D.clean({"template": "parents"})["with"] == ["partner", "parents"]
    assert D.clean({"template": "parents"})["scenery"] == "town"
    old = D.clean({"me": "man", "partner": True, "place": "beach", "has": "cafe", "name": "Salt"})
    assert (
        old["template"] == "custom" and old["scenery"] == "sea" and old["home"] == "cafe" and old["with"] == ["partner"]
    )
    assert D.clean(None) == D.defaults()
    assert D.describe(D.clean({"template": "hills"})) == "Maggi Point, your café in Kasol with your partner"
    assert (
        D.describe(D.clean({"template": "parents"}))
        == "your own house in my hometown with your partner and your parents"
    )


def test_good_months_build_and_bad_ones_take_a_point():
    assert D.points([-1.0, 0.0, 0.05]) == 4  # sooner +2, on plan +1, a few days later still on plan +1
    assert D.points([0.5, 0.5, -0.6]) == 2  # never below nothing: 0, 0, then +2
    assert D.points([-0.6, -0.6, 2.0]) == 3


def test_stages_are_fixed_rules():
    assert D.level_of(0, 0.0)["name"] == "An empty plot" and D.level_of(0, 0.0)["fill"] == 0
    lv = D.level_of(8, 0.03)
    assert (lv["name"], lv["fill"], lv["next"], lv["next_in"]) == ("Walls and a roof", 0.2, "Your people are here", 4)
    top = D.level_of(30, 0.4)  # all built: the lights wait for your FIRE number
    assert top["name"] == "Your people are here" and top["fill"] == 0.4 and top["next_in"] is None
    assert D.level_of(1, 1.2)["name"] == "Full freedom" and D.level_of(1, 1.2)["next"] is None


def test_a_bad_month_gets_one_concrete_step_from_your_own_spending():
    earlier = [{"spend": {"Food": 8000, "Shopping": 3000}}, {"spend": {"Food": 10000, "Shopping": 3000}}]
    month = {"spend": {"Food": 21000, "Shopping": 4000}}
    step = D.recovery(month, earlier, 2.0, 15000)
    assert step["category"] == "Food" and step["keep"] == 9000 and step["was"] == 21000
    assert step["text"] == "Next month, keep Food to about ₹9,000 (it was ₹21,000)."
    flat = D.recovery({"spend": {"Food": 9000}}, earlier, 1.0, 12000)  # nothing rose: the gap to the plan
    assert (
        flat["kind"] == "plan" and flat["text"] == "Next month, save ₹12,000 more than the plan, about ₹2,800 a week."
    )
    assert D.recovery(month, earlier, 0.0, 15000) is None  # a good month needs no step


def facts():
    g = {"dream": D.clean({"template": "hills"}), "level": D.level_of(4, 0.2), "progress": 0.2, "savings_rate": 31,
         "free_at": 46.3, "target": 50, "month_change": 1.5, "month_name": "November 2026",
         "step": {"text": "Next month, keep Food to about ₹9,000 (it was ₹21,000)."}}  # fmt: skip
    return D.facts(g)


def test_our_words_use_only_the_facts():
    f = facts()
    text = D.words(f)
    assert "November 2026: The foundation is laid." in text and "20% of the way" in text and "keep Food" in text
    assert D.safe(text, f)


def test_the_local_ai_may_not_invent_numbers(monkeypatch):
    f = facts()
    store: dict = {}
    monkeypatch.setattr(D.settings_store, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(D.settings_store, "set", store.__setitem__)
    said = {"response": "You're 20% there, and at 46 you'll pour chai at Maggi Point. Keep Food to ₹9,000."}
    monkeypatch.setattr(ai, "_call", lambda path, payload, timeout=0: said)
    assert D.narrate(f) == {"text": said["response"], "by": "ai"} and D.cached(f) == said["response"]
    store.clear()
    said["response"] = "You're 20% there and will have ₹5 crore by 2040."  # 5 and 2040 are not in the facts
    out = D.narrate(f)
    assert out["by"] == "ours" and "number that isn't yours" in out["note"]

    def down(path, payload, timeout=0):
        raise ai.AIUnavailable("Local AI (Ollama) isn't reachable")

    monkeypatch.setattr(ai, "_call", down)
    assert D.narrate(f)["by"] == "ours"


def test_only_this_laptop():
    with pytest.raises(ai.AIUnavailable):
        ai._assert_local("http://example.com:11434/api/generate")
