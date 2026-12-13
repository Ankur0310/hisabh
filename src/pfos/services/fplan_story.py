"""This month's story (D92, hisabh Plus): your freedom game told as a short video script, one scene at a time.

The story follows the future you. Where you live on a weekday at your freedom age depends on how you're doing:
a rented room, your own home, a home with a view, weekdays by the sea. A good month moves you up a world; a bad one
takes you back ("last month you were by the sea; this month you're back in the room").

The script has no rupee amounts from your statements, no names and no accounts: only ages, time and your goals'
names, so it can be handed to a video tool. Each scene says what is heard and what is seen.
"""

from __future__ import annotations

from datetime import date

WORLDS = (
    {"name": "a rented room", "visual": "A small rented room at dawn, an alarm ringing, a laptop bag by the door."},
    {"name": "your own home", "visual": "A calm apartment that is yours, morning light, tea on the table, no rush."},
    {
        "name": "a home with a view",
        "visual": "A house in the hills, a wide balcony, mist over green slopes, slow coffee.",
    },
    {"name": "weekdays by the sea", "visual": "A quiet beach on a Tuesday morning, bare feet in the water, no phone."},
)


def world_of(free_at: float | None, target: float) -> int:
    """Which world you're in: by how far ahead of your target (or behind it) you'll be free."""
    if free_at is None:
        return 0
    ahead = target - free_at
    if ahead >= 3:
        return 3
    if ahead >= 0:
        return 2
    return 1 if ahead >= -2 else 0


def _span(months: float) -> str:
    m = abs(months)
    if m < 0.25:
        return "a few days"
    if m < 1:
        w = round(m * 4.35)
        return f"{w} week{'s' if w != 1 else ''}"
    if m >= 12:
        y = round(m / 12, 1)
        return f"{y:g} years"
    r = round(m)
    return f"{r} month{'s' if r != 1 else ''}"


def _age(a: float) -> str:
    y = int(a)
    m = round((a - y) * 12)
    return f"{y + 1}" if m == 12 else (f"{y} and {m} month{'s' if m != 1 else ''}" if m else f"{y}")


def build(game: dict, today: date) -> dict | None:
    """The story for the latest month with statements, or None until the game knows your freedom age."""
    free = game.get("free_at")
    if free is None or game.get("needs"):
        return None
    target = float(game["target"])
    known = [m for m in game.get("months") or [] if m.get("months") is not None]
    month = known[-1] if known else None
    change = float(month["months"]) if month else 0.0  # > 0: this month cost time
    now = world_of(free, target)
    before = world_of(free - change / 12, target)  # where you were before this month
    world = WORLDS[now]
    free_year = today.year + round(free - float(game["age"]))
    scenes = [
        {
            "title": "Future you",
            "narration": f"It's {free_year}. You're {_age(free)}, and today is a weekday. You don't have to go anywhere.",
            "visual": world["visual"],
            "world": now,
            "seconds": 5,
        }
    ]
    if month and abs(change) >= 0.1:
        lost = change > 0
        scenes.append(
            {
                "title": "This month",
                "narration": (
                    f"This month cost you {_span(change)} of that freedom." if lost
                    else f"This month bought you {_span(change)} of that freedom."
                ),
                "visual": (
                    "An hourglass; sand runs faster, the beach in the background fades." if lost
                    else "An hourglass turns over; the sand slows and the scene behind it gets brighter."
                ),
                "world": now,
                "seconds": 4,
            }
        )  # fmt: skip
        if now != before:
            scenes.append(
                {
                    "title": "The world changes",
                    "narration": (
                        f"Last month you were in {WORLDS[before]['name']}. This month you're back in {world['name']}."
                        if now < before
                        else f"Last month you were in {WORLDS[before]['name']}. Now you're in {world['name']}."
                    ),
                    "visual": f"Wipe from: {WORLDS[before]['visual']} To: {world['visual']}",
                    "world": now,
                    "seconds": 5,
                }
            )
    else:
        scenes.append(
            {
                "title": "This month",
                "narration": "This month went to plan. Your freedom date held still. Steady is how it's won.",
                "visual": "The same scene, a calendar page turns quietly in the wind.",
                "world": now,
                "seconds": 4,
            }
        )
    ahead = target - free
    scenes.append(
        {
            "title": "Where you're heading",
            "narration": (
                f"You'll be free at {_age(free)}: {_span(ahead * 12)} before your target of {int(target)}."
                if ahead >= 0
                else f"You'll be free at {_age(free)}: {_span(-ahead * 12)} after your target of {int(target)}."
            ),
            "visual": "A road winding toward the scene; a milestone stone shows the age.",
            "world": now,
            "seconds": 4,
        }
    )
    for g in (game.get("life_at") or [])[:2]:
        scenes.append(
            {
                "title": g["name"],
                "narration": f"At {g['age']}: {g['name']}.",
                "visual": f"A short moment of that goal coming true: {g['name']}, warm light.",
                "world": now,
                "seconds": 3,
            }
        )
    nxt = next((lv for lv in game.get("levels") or [] if not lv.get("got")), None)
    if nxt:
        scenes.append(
            {
                "title": "Next level",
                "narration": f"Next level: {nxt['name']}. {nxt['life']}",
                "visual": "A door at the end of a corridor, light behind it, a lock clicking open.",
                "world": now,
                "seconds": 4,
            }
        )
    days = game.get("days_per")
    if days:
        scenes.append(
            {
                "title": "Your move",
                "narration": f"Every ten thousand rupees you don't spend buys {round(days)} days of this.",
                "visual": world["visual"] + " The camera pulls back slowly.",
                "world": now,
                "seconds": 4,
            }
        )
    return {
        "month": month["month"] if month else f"{today:%Y-%m}",
        "world": now,
        "world_name": world["name"],
        "moved": now - before,
        "scenes": scenes,
        "seconds": sum(sc["seconds"] for sc in scenes),
        "script": script(scenes),
    }


def script(scenes: list[dict]) -> str:
    """Plain text for a video tool: what is heard and what is seen, scene by scene."""
    out = []
    for i, sc in enumerate(scenes, 1):
        out.append(f"SCENE {i} ({sc['seconds']}s): {sc['title']}\nVOICE: {sc['narration']}\nVISUAL: {sc['visual']}")
    return "\n\n".join(out) + "\n"
