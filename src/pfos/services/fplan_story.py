"""This month's story (D92, hisabh Plus): one short film, one arc, from your plot today to the life you wrote.

It opens on the plot as it stands, shows what this month did to it (a good month: it rises; a month that cost time:
the light dims and the work pauses, nothing is torn down), gives one step after a bad month, then time-lapses to the
life you wrote, where you are at the age you'd be free at. At most one number is said: that age.

The script has no rupee amounts from your statements, no names and no accounts, so it can be handed to a video tool.
Each scene says what is heard and what is seen, and carries what the film animates: build (stage + fill, from/to),
light (1 bright, from/to) and the person's age (before -> age).
"""

from __future__ import annotations

from datetime import date

from pfos.services import fplan_dream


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
    progress = float(game.get("progress") or 0)
    level = game.get("level") or fplan_dream.level_of(0, progress)
    known = [m for m in game.get("months") or [] if m.get("months") is not None]
    month = known[-1] if known else None
    change = float(month["months"]) if month else 0.0  # > 0: this month cost time
    mood = "good" if change <= -0.5 else "steady" if change < 0.1 else "bad"  # as fplan_dream.points counts them
    now = level["index"] + level["fill"]
    was_level = fplan_dream.level_of(fplan_dream.points([m["months"] for m in known[:-1]]), progress)
    # a month that cost time pauses the work; the house is never shown coming down
    was = now if mood == "bad" or not month else min(now, was_level["index"] + was_level["fill"])
    shown = level if was == now else was_level
    age = float(game.get("age") or free)
    home = {"cafe": "café", "house": "home", "apartment": "home"}[dream["home"]]
    place = dream["place_name"] or "your place"
    look = scene_text(dream)

    def sc(title, narration, visual, kind, seconds, build, light=(1.0, 1.0), at=age, before=None, **more):
        return {"title": title, "narration": narration, "visual": visual, "kind": kind, "seconds": seconds,
                "age": round(at, 2), "before": round(at if before is None else before, 2),
                "build": [round(build[0], 3), round(build[1], 3)], "light": list(light), **more}  # fmt: skip

    scenes = [
        sc("Your plot", f"Your {home} in {place}. {shown['name']}, so far.",
           f"Dawn. The camera comes down from the sky onto the plot: {shown['shows'].lower()} "
           "You stand in front of it, as you are today.", "today", 5, (was, was)),
    ]  # fmt: skip
    if month:
        name = date.fromisoformat(f"{month['month']}-01").strftime("%B")
        if mood == "bad":
            scenes.append(sc("This month", f"{name} cost a little time. The work paused for a while.",
                             "A cloud covers the sun and the scene dims. The builder puts the tools down and sits "
                             "with a cup of chai. Nothing is torn down.", "month", 5, (now, now), (1.0, 0.55),
                             mood=mood))  # fmt: skip
        else:
            said = f"{name} was a good month. It rose a little more." if mood == "good" else (
                f"{name} went to plan. One more row of bricks.")  # fmt: skip
            scenes.append(sc("This month", said, "Warm light. The builder works, and the house visibly rises.",
                             "month", 5, (was, now), mood=mood))  # fmt: skip
    step = game.get("step")
    if step and mood == "bad":  # one concrete step, without the amounts (the script can go to a video tool)
        said = (
            f"Next month, go easier on {step['category']}, and the work starts again."
            if step.get("kind") == "category"
            else "Next month, put a little more aside, and the work starts again."
        )
        scenes.append(sc("Next month", said, "The cloud moves off. The builder stands and picks up the tools.",
                         "step", 4, (now, now), (0.55, 0.9)))  # fmt: skip
    light = scenes[-1]["light"][1]
    scenes.append(sc("Month after month", "Month after month, it keeps rising.",
                     "A time-lapse: clouds race, seasons turn, the house is finished and painted, your people "
                     "arrive. You grow older as it rises.", "journey", 6, (now, 4.0), (light, 1.0), free, age))  # fmt: skip
    own = dream.get("text") or ""
    scenes.append(sc("The life you wrote", f"One morning, it's all here. You're {int(free)}. {own}".strip(), f"Morning light, lights on. {look}. {own}".strip(),
                     "life", 7, (4.0, 4.0), at=free))  # fmt: skip
    return {
        "month": month["month"] if month else f"{today:%Y-%m}",
        "mood": mood if month else "steady",
        "before": round(age, 2),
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
