"""Your dream life (D93, hisabh Plus): an illustrated story that your real numbers move toward FIRE each month.

- Templates: at home with your parents, settled abroad, a hill station (a Maggi café in Kasol), or your own words.
  You personalise the place, the kind of home and who lives with you.
- Stages come from code, never from a model. Good months build your dream: a month that gets you free sooner earns
  2 build points, one on plan 1, one that costs time takes 1 away. Points build an empty plot into a foundation,
  walls and a roof, then your people arrive; full freedom (lights on) only when you have your FIRE number. FIRE
  progress (what you have / your FIRE number in today's money) is shown beside it, as it is.
- A bad month takes a build point and always comes with one concrete step for next month (from your own spending).
  Never shaming.
- The narration can be written by the local AI (Ollama on this laptop only). It gets the summary numbers, never a
  transaction; any number it writes that isn't in those facts makes us use our own words instead.

Nothing here makes a network call beyond 127.0.0.1.
"""

from __future__ import annotations

import hashlib
import json
import re

from pfos import settings_store

TEMPLATES: dict[str, dict] = {
    "hills": {"label": "A hill station", "place_name": "Kasol", "home": "cafe", "name": "Maggi Point",
              "with": ["partner"], "scenery": "hills"},
    "parents": {"label": "At home with my parents", "place_name": "my hometown", "home": "house", "name": "",
                "with": ["parents", "partner"], "scenery": "town"},
    "abroad": {"label": "Settled abroad", "place_name": "Lisbon", "home": "apartment", "name": "",
               "with": ["partner"], "scenery": "city"},
    "custom": {"label": "My own dream", "place_name": "", "home": "house", "name": "", "with": [], "scenery": "sea"},
}  # fmt: skip
HOMES = ("cafe", "house", "apartment")
WITH = ("partner", "kids", "parents")
SCENERY = ("hills", "town", "city", "sea")
LEVELS = (  # (build points from good months, name, what the scene shows); the last one needs real FIRE
    (0, "An empty plot", "An empty plot and a signboard. Good months build it."),
    (3, "The foundation", "The foundation is laid. Your dream has a footprint."),
    (7, "Walls and a roof", "Walls and a roof. You can walk through it now."),
    (12, "Your people are here", "Painted, named, and the people you want around you have arrived."),
    (None, "Full freedom", "Lights on, doors open. Work is a choice."),
)
NARRATIONS = "fplan_narrations"  # {facts hash: text the local AI wrote}


def defaults() -> dict:
    t = TEMPLATES["hills"]
    return {"template": "hills", "me": "man", "place_name": t["place_name"], "home": t["home"], "name": t["name"],
            "with": list(t["with"]), "scenery": t["scenery"], "text": ""}  # fmt: skip


def clean(d: dict | None) -> dict:
    """Your dream as saved, with anything unknown replaced by the template's own. Reads the first version too."""
    d = dict(d or {})
    if "template" not in d and ("place" in d or "has" in d):  # the first version: place / has / partner
        old = d
        d = {
            "template": "hills" if old.get("place") == "hills" else "custom",
            "me": old.get("me"),
            "home": {"cafe": "cafe", "home": "house"}.get(old.get("has") or "", "house"),
            "name": old.get("name") or "",
            "with": ["partner"] if old.get("partner") else [],
            "scenery": {"beach": "sea", "city": "city"}.get(old.get("place") or "", "hills"),
            "text": old.get("text") or "",
        }
    tpl = str(d.get("template")) if d.get("template") in TEMPLATES else "hills"
    base = TEMPLATES[tpl]
    return {
        "template": tpl,
        "me": d.get("me") if d.get("me") in ("man", "woman") else "man",
        "place_name": str(d.get("place_name") if d.get("place_name") is not None else base["place_name"])[:40],
        "home": d.get("home") if d.get("home") in HOMES else base["home"],
        "name": str(d.get("name") if d.get("name") is not None else base["name"])[:30],
        "with": [w for w in WITH if w in (d["with"] if isinstance(d.get("with"), list) else base["with"])],
        "scenery": d.get("scenery") if d.get("scenery") in SCENERY else base["scenery"],
        "text": str(d.get("text") or "")[:400],
    }


def points(changes: list[float]) -> int:
    """Build points from your months, oldest first: a month that got you there sooner +2, one on plan +1, one that
    cost time -1 (never below nothing). Good months build the house; bad ones leave the plot as it is."""
    p = 0
    for c in changes:
        p = max(0, p + (2 if c <= -0.5 else 1 if c < 0.1 else -1))
    return p


def level_of(pts: int, progress: float) -> dict:
    """The stage for these build points; the last one, full freedom, only when you have your FIRE number."""
    if progress >= 1:
        i = len(LEVELS) - 1
        return {"index": i, "name": LEVELS[i][1], "shows": LEVELS[i][2], "fill": 1.0, "points": pts, "next": None,
                "next_in": None}  # fmt: skip
    built = [k for k, (lo, _, _) in enumerate(LEVELS) if lo is not None and pts >= lo]
    i = built[-1]
    lo = LEVELS[i][0] or 0
    hi = LEVELS[i + 1][0]
    fill = min(1.0, progress) if hi is None else (pts - lo) / (hi - lo)
    return {
        "index": i,
        "name": LEVELS[i][1],
        "shows": LEVELS[i][2],
        "fill": round(fill, 3),
        "points": pts,
        "next": LEVELS[i + 1][1],
        "next_in": None if hi is None else hi - pts,  # build points still to earn (None: needs your FIRE number)
    }


def recovery(month: dict | None, earlier: list[dict], cost_months: float | None, shortfall: float) -> dict | None:
    """One concrete step for next month after a month that cost time: the spending that rose most against your
    own recent months, else the gap to the plan. None after a month that didn't cost time."""
    if not month or cost_months is None or cost_months < 0.1:
        return None
    now = month.get("spend") or {}
    avg: dict[str, float] = {}
    for m in earlier:
        for k, v in (m.get("spend") or {}).items():
            avg[k] = avg.get(k, 0) + v / max(1, len(earlier))
    rises = sorted(((now[k] - avg.get(k, 0), k) for k in now), reverse=True)
    if earlier and rises and rises[0][0] >= 1000:
        up, cat = rises[0]
        keep = round(avg.get(cat, 0), -2)
        return {"kind": "category", "category": cat, "was": round(now[cat]), "keep": keep, "save": round(up, -2),
                "text": f"Next month, keep {cat} to about {_inr(keep)} (it was {_inr(now[cat])})."}  # fmt: skip
    gap = max(0.0, round(shortfall, -2))
    if gap <= 0:
        return None
    return {"kind": "plan", "save": gap, "week": round(gap / 4.35, -2),
            "text": f"Next month, save {_inr(gap)} more than the plan, about {_inr(gap / 4.35)} a week."}  # fmt: skip


def _inr(x: float) -> str:
    x = round(x / 100) * 100
    s = f"{int(abs(x)):d}"
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2) : i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return "₹" + s


def describe(d: dict) -> str:
    """The dream in a line: where, what kind of home, with whom."""
    home = {"cafe": "your own café", "house": "your own house", "apartment": "your own apartment"}[d["home"]]
    if d["home"] == "cafe" and d.get("name"):
        home = f"{d['name']}, your café"
    place = (
        d.get("place_name")
        or {"hills": "the hills", "town": "your town", "city": "the city", "sea": "the sea"}[d["scenery"]]
    )
    who = {"partner": "your partner", "kids": "your children", "parents": "your parents"}
    people = [who[w] for w in d.get("with") or []]
    w = (" with " + (", ".join(people[:-1]) + " and " + people[-1] if len(people) > 1 else people[0])) if people else ""
    return f"{home} in {place}{w}"


# ------------------------------------------------------------------ narration: our words, or the local AI's
def facts(g: dict) -> dict:
    """Everything the narration may say, as numbers and words worked out by code."""
    d = g["dream"]
    lv = g["level"]
    out = {
        "month": g.get("month_name") or "",
        "dream": describe(d),
        "own_words": d.get("text") or "",
        "level": lv["name"],
        "scene": lv["shows"],
        "fire_progress_percent": round(g["progress"] * 100),
        "next_level": lv["next"] or "",
        "build_points_to_next_level": lv["next_in"] if lv["next_in"] is not None else "",
        "savings_rate_percent": g["savings_rate"] if g["savings_rate"] is not None else "",
        "projected_free_age": int(g["free_at"]) if g.get("free_at") else "",
        "target_age": int(g["target"]),
        "this_month_moved_freedom_by_months": round(g["month_change"], 1) if g.get("month_change") is not None else "",
        "step_for_next_month": (g.get("step") or {}).get("text", ""),
    }
    return out


def words(f: dict) -> str:
    """Our own narration from the facts: always there, and the fallback for the local AI."""
    first = f"{f['month']}: {f['scene']}" if f["month"] else f["scene"]
    parts = [first, f"You're {f['fire_progress_percent']}% of the way to {f['dream']}."]
    ch = f["this_month_moved_freedom_by_months"]
    if ch != "" and ch >= 0.1:
        parts.append("This month set you back a little: the scene stepped back with it. It comes back.")
    elif ch != "" and ch <= -0.1:
        parts.append("This month moved you closer. You can see it in the scene.")
    if f["projected_free_age"]:
        parts.append(f"At this pace you're there at {f['projected_free_age']}; your target is {f['target_age']}.")
    if f["step_for_next_month"]:
        parts.append(f["step_for_next_month"])
    elif f["next_level"] and f["build_points_to_next_level"] != "":
        parts.append(f"Next: {f['next_level']}, {f['build_points_to_next_level']} more build points away.")
    elif f["next_level"]:
        parts.append(f"Next: {f['next_level']}, when you reach your FIRE number.")
    return " ".join(parts)


PROMPT = """You write one short paragraph (3 to 4 sentences) for a personal finance app's monthly "dream life" story.
Speak to the reader as "you". Warm, hopeful, concrete, never shaming, no advice beyond the step given.
Describe the scene of their dream at this stage, then where they stand, then the step for next month if there is one.
Use ONLY the numbers in the facts below, written exactly as given. Do not invent any other number, amount, date or name.
Reply with the paragraph only.

Facts:
{facts}"""


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def safe(text: str, f: dict) -> bool:
    """Every number in the model's text must be one of the facts' numbers (so it never invents figures)."""
    allowed = _numbers(json.dumps(f, ensure_ascii=False))
    return bool(text.strip()) and _numbers(text) <= allowed


def key(f: dict) -> str:
    return hashlib.sha256(json.dumps(f, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def cached(f: dict) -> str | None:
    try:
        return json.loads(settings_store.get(NARRATIONS, "") or "{}").get(key(f))
    except Exception:  # noqa: BLE001 — no settings yet (or unreadable): no cached words
        return None


def narrate(f: dict) -> dict:
    """Ask the local AI for the narration (127.0.0.1 only). Our own words if it's missing, slow or invents numbers."""
    hit = cached(f)
    if hit:
        return {"text": hit, "by": "ai"}
    from pfos.tagging import ai

    try:
        out = ai._call(
            "/api/generate",
            {"model": ai.model(), "prompt": PROMPT.format(facts=json.dumps(f, ensure_ascii=False, indent=1)),
             "stream": False, "options": {"temperature": 0.6, "num_predict": 220}},
            timeout=180,
        )  # fmt: skip
    except ai.AIUnavailable as e:
        return {"text": words(f), "by": "ours", "note": str(e)}
    text = str(out.get("response") or "").strip().strip('"')
    if not safe(text, f):
        return {
            "text": words(f),
            "by": "ours",
            "note": "The local AI wrote a number that isn't yours, so these are our words.",
        }
    try:
        saved = json.loads(settings_store.get(NARRATIONS, "") or "{}")
    except ValueError:
        saved = {}
    saved[key(f)] = text
    settings_store.set(NARRATIONS, json.dumps(dict(list(saved.items())[-24:]), ensure_ascii=False))
    return {"text": text, "by": "ai"}
