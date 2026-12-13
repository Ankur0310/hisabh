"""This month's story (D92, hisabh Plus): the future you, living the life you wrote, told as a short video script.

You write your life for when you're free once (for example a café in the hills with your wife). That scene stays the
same every month. What changes is how old you are in it: the age you'd be free at. A good month and the person in
the scene is younger; a bad one and they've aged; four careless months and they're grey.

The script has no rupee amounts from your statements, no names and no accounts: only ages, time and your words for
your life, so it can be handed to a video tool. Each scene says what is heard and what is seen (and at what age).
"""

from __future__ import annotations

from datetime import date

from pfos.services import fplan_dream


def _span(months: float) -> str:
    m = abs(months)
    if m < 0.25:
        return "a few days"
    if m < 1:
        w = round(m * 4.35)
        return f"{w} week{'s' if w != 1 else ''}"
    if m >= 12:
        return f"{round(m / 12, 1):g} years"
    r = round(m)
    return f"{r} month{'s' if r != 1 else ''}"


def _age(a: float) -> str:
    y = int(a)
    m = round((a - y) * 12)
    return f"{y + 1}" if m == 12 else (f"{y} and {m} month{'s' if m != 1 else ''}" if m else f"{y}")


def scene_text(dream: dict, level: dict | None = None) -> str:
    """The dream at this stage, as one line for the screen (a neutral character; no face, no names)."""
    who = "a woman" if dream.get("me") == "woman" else "a man"
    line = f"{who.capitalize()} at {fplan_dream.describe(dream).replace('your ', 'their ')}"
    return f"{line}. Stage: {level['name']}: {level['shows']}" if level else line


def build(game: dict, today: date) -> dict | None:
    """The story for the latest month with statements, or None until the game knows your freedom age."""
    free = game.get("free_at")
    if free is None or game.get("needs"):
        return None
    dream = fplan_dream.clean(game.get("dream"))
    level = game.get("level")
    target = float(game["target"])
    known = [m for m in game.get("months") or [] if m.get("months") is not None]
    month = known[-1] if known else None
    change = float(month["months"]) if month else 0.0  # > 0: this month cost time
    before = free - change / 12
    look = scene_text(dream, level)
    free_year = today.year + round(free - float(game["age"]))
    own = dream.get("text") or ""
    life = fplan_dream.describe(dream)
    with_ = ""

    def sc(title, narration, visual, age, seconds, kind="life", **more):
        return {"title": title, "narration": narration, "visual": visual, "age": round(age, 2), "seconds": seconds,
                "kind": kind, **more}  # fmt: skip

    scenes = [
        sc("The life you wrote", f"It's {free_year}. You're {_age(free)}. A weekday morning at {life}.{with_}",
           f"{look}. {own}".strip(), free, 6),
    ]  # fmt: skip
    if level:
        nxt = (
            f" {level['next_in']} more build points to {level['next'].lower()}."
            if level.get("next_in")
            else f" Next: {level['next'].lower()}, when you reach your FIRE number."
            if level.get("next")
            else ""
        )
        said = f"Today, your good months have built this: {level['name'].lower()}.{nxt}"
        scenes.append(sc(level["name"], said, look, free, 5, "stage"))
    if month and abs(change) >= 0.1:
        if change > 0:
            said = f"This month aged you {_span(change)} in this picture."
            if _age(before) != _age(free):
                said += f" You get here at {_age(free)} now, not {_age(before)}."
            scenes.append(sc("This month", said, f"The same scene. The person ages from {_age(before)} to {_age(free)}: "
                             "greyer hair, slower movements. Nothing else changes.", free, 6, "month",
                             before=round(before, 2)))  # fmt: skip
        else:
            said = f"This month made you {_span(change)} younger in this picture."
            if _age(before) != _age(free):
                said += f" You get here at {_age(free)} now, not {_age(before)}."
            scenes.append(sc("This month", said, f"The same scene. The person gets younger, from {_age(before)} to "
                             f"{_age(free)}: darker hair, more energy. Nothing else changes.", free, 6, "month",
                             before=round(before, 2)))  # fmt: skip
    else:
        scenes.append(sc("This month", "This month went to plan. You'll still get here at the same age.",
                         "The same scene, still. A calendar page turns in the wind.", free, 4, "month",
                         before=round(free, 2)))  # fmt: skip
    step = game.get("step")
    if step:  # one concrete step, without the amounts (the script can go to a video tool)
        said = (
            f"Next month, keep {step['category']} closer to your usual months. That wins it back."
            if step.get("kind") == "category"
            else "Next month, save a little more than the plan. That wins it back."
        )
        scenes.append(
            sc("Next month", said, "The scene brightens again as a hand turns a calendar page.", free, 4, "step")
        )
    ahead = target - free
    scenes.append(
        sc(
            "Your target",
            f"Your target was {int(target)}. You're on course to be here {_span(abs(ahead) * 12)} "
            + ("sooner." if ahead >= 0 else "later."),
            "A road toward the scene; a milestone stone shows the age.",
            free,
            4,
            "target",
            target=target,
        )  # fmt: skip
    )
    for g in (game.get("life_at") or [])[:2]:
        scenes.append(sc(g["name"], f"On the way, at {g['age']}: {g['name']}.",
                         f"A short moment of that goal coming true: {g['name']}.", float(g["age"]), 3, "goal"))  # fmt: skip
    days = game.get("days_per")
    if days:
        scenes.append(sc("Your move", f"Every ten thousand rupees you don't spend gets you here {round(days)} days sooner.",
                         f"{look}. The camera pulls back slowly.", free, 5, "move", days=round(days)))  # fmt: skip
    return {
        "month": month["month"] if month else f"{today:%Y-%m}",
        "before": round(before, 2),
        "free_at": free,
        "scenes": scenes,
        "seconds": sum(s["seconds"] for s in scenes),
        "script": script(scenes),
    }


def script(scenes: list[dict]) -> str:
    """Plain text for a video tool: what is heard and what is seen, scene by scene."""
    out = []
    for i, s in enumerate(scenes, 1):
        out.append(
            f"SCENE {i} ({s['seconds']}s): {s['title']}\nVOICE: {s['narration']}\n"
            f"VISUAL (person aged {_age(s['age'])}): {s['visual']}"
        )
    return "\n\n".join(out) + "\n"
