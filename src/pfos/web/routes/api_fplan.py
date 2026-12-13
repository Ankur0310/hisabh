"""Financial plan (D90): the plan's inputs, its year-by-year projection, how you're doing against it, and the
progress score. Import an adviser's Excel plan, or start from what the app already knows."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile

from pfos.db.session import session_scope
from pfos.importers import fp_excel
from pfos.services import fplan, fplan_track

router = APIRouter(prefix="/api/v1/fplan")


def _page() -> dict:
    with session_scope() as s:
        out = fplan_track.build(s)
    if not out.get("empty"):
        fplan_track.remember(out, date.today())
        out["score_history"] = fplan_track.history()
        if out.get("game"):
            from pfos.services import fplan_game

            out["game"]["history"] = fplan_game.history()
    return out


@router.get("")
def fplan_page():
    return _page()


def _clean(p: dict) -> dict:
    """Keep only what the plan knows, with numbers as numbers."""
    base = fplan.defaults()
    p = fplan.merge(base, p)
    try:
        if p["dob"]:
            date.fromisoformat(p["dob"])
        p["retire_age"] = int(p["retire_age"])
        p["life_age"] = int(p["life_age"])
    except (TypeError, ValueError):
        raise HTTPException(400, "Check the date of birth and the ages.") from None
    if not 18 <= p["retire_age"] < p["life_age"] <= 110:
        raise HTTPException(400, "Retirement age must come before the age the plan runs to.")
    for k in fplan.CLASSES:
        c = p["classes"].setdefault(k, base["classes"][k])
        for f in ("current", "sip", "step_up", "return"):
            c[f] = float(c.get(f) or 0)
    p["expenses"] = [
        {"name": str(e.get("name") or "Expense")[:60], "monthly": float(e.get("monthly") or 0),
         "inflation": float(e.get("inflation") or 0)}
        for e in p["expenses"]
    ]  # fmt: skip
    p["goals"] = [
        {"name": str(g.get("name") or "Goal")[:60], "year": int(g.get("year") or date.today().year),
         "cost": float(g.get("cost") or 0), "inflation": float(g.get("inflation") or 0),
         "every": int(g.get("every") or 0), "until": int(g.get("until") or 0)}
        for g in p["goals"]
    ]  # fmt: skip
    p["accounts"] = {str(k): v for k, v in (p.get("accounts") or {}).items() if v in (*fplan.CLASSES, "none")}
    p["outside"] = {k: float(v or 0) for k, v in (p.get("outside") or {}).items() if k in fplan.CLASSES}
    p["dream"] = clean_dream(p.get("dream") or {})
    return p


def clean_dream(d: dict) -> dict:
    base = fplan.defaults()["dream"]
    return {
        "me": d.get("me") if d.get("me") in ("man", "woman") else base["me"],
        "partner": bool(d.get("partner", base["partner"])),
        "place": d.get("place") if d.get("place") in ("hills", "beach", "city") else base["place"],
        "has": d.get("has") if d.get("has") in ("cafe", "home", "none") else base["has"],
        "name": str(d.get("name") or "")[:30],
        "text": str(d.get("text") or "")[:400],
    }


@router.post("/dream")
def fplan_dream(body: dict):
    """Your life when you're free (the freedom game's scene). Only this part of the plan changes."""
    p = fplan.load()
    if not p:
        raise HTTPException(409, "Make your plan first.")
    p["dream"] = clean_dream(body.get("dream") or {})
    fplan.save(p)
    return _page()


@router.post("")
def fplan_save(body: dict):
    """Save the plan. `restart`: measure from today (what you hold now becomes the plan's starting point)."""
    p = _clean(body.get("plan") or {})
    old = fplan.load()
    if body.get("restart") or not (old.get("start") or p.get("start")):
        p["start"] = _start_now(p)
    else:
        p["start"] = old.get("start") or p.get("start")
    fplan.save(p)
    return _page()


def _start_now(p: dict, values: dict | None = None) -> dict:
    if values is None:
        with session_scope() as s:
            values = fplan_track.actual(s, p)["by_class"]
    return {"date": date.today().isoformat(), "values": values}


@router.post("/import")
async def fplan_import(file: UploadFile = File(...)):
    """An adviser's Excel plan: its inputs become the plan; its 'current value' column is where the plan began.
    Your account choices and amounts held outside the app stay as they were."""
    data = await file.read()
    try:
        p = fp_excel.read(data, file.filename or "")
    except fp_excel.NotAPlan as e:
        raise HTTPException(400, str(e)) from None
    old = fplan.load()
    p["accounts"], p["outside"] = old.get("accounts", {}), old.get("outside", {})
    p["start"] = _start_now(p, {k: c["current"] for k, c in p["classes"].items()})
    fplan.save(_clean(p) | {"start": p["start"]})
    return _page()


@router.post("/from-app")
def fplan_from_app():
    """A first plan from the app's own numbers (holdings, average income and spending), to edit."""
    with session_scope() as s:
        p = fplan_track.suggest(s, date.today())
    p["start"] = {"date": date.today().isoformat(), "values": {k: c["current"] for k, c in p["classes"].items()}}
    fplan.save(p)
    return _page()
