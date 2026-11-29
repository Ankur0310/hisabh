"""Local AI: set it up first (find Ollama, use a model you have, or download one), test it, run it."""

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from pfos.db.session import session_scope
from pfos.tagging import engine, local_ai
from pfos.web.templating import templates

router = APIRouter()
BACKS = ("/ai", "/welcome/read", "/inbox")


def _back(nxt: str, msg: str = "") -> RedirectResponse:
    base = nxt if nxt in BACKS else "/ai"
    return RedirectResponse(base + (f"?msg={quote(msg)}" if msg else ""), status_code=303)


def panel_context(test: dict | None = None) -> dict:
    setup = local_ai.state()
    pending = engine.pending_groups() if setup.ready else 0
    return {"setup": setup, "pending": pending, "run": dict(engine.STATUS), "test": test, "proposals": engine.PROPOSALS}


@router.get("/ai")
def ai_page(request: Request, msg: str = ""):
    return templates.TemplateResponse(
        request, "ai.html", {"active": "/ai", "msg": msg, "back": "/ai", **panel_context()}
    )


@router.get("/ai/status")
def ai_state():
    st = local_ai.state(auto=False)
    return JSONResponse({"state": st.state, "chosen": st.chosen, "pull": st.pull, "run": dict(engine.STATUS)})


@router.post("/ai/model")
async def ai_choose(request: Request):
    f = await request.form()
    name = str(f.get("model", "")).strip()
    nxt = str(f.get("next", "/ai"))
    known = {m.name for m in local_ai.state(auto=False).models}
    if name not in known:
        return _back(nxt, "Pick one of the models listed.")
    local_ai.choose(name)
    return _back(nxt, f"The app now uses {name}.")


@router.post("/ai/pull")
async def ai_pull(request: Request):
    f = await request.form()
    name = str(f.get("model", "")).strip()
    nxt = str(f.get("next", "/ai"))
    if name not in (local_ai.BIG[0], local_ai.SMALL[0]):
        return _back(nxt, "Pick one of the suggested models.")
    started = local_ai.start_pull(name)
    return _back(nxt, f"Downloading {name}." if started else "A download is already running.")


@router.post("/ai/test")
async def ai_test(request: Request):
    with session_scope() as s:
        _, exp, inc = engine._cat_maps(s)
    result = local_ai.try_it(exp, inc)
    return templates.TemplateResponse(
        request, "ai.html", {"active": "/ai", "msg": "", "back": "/ai", **panel_context(test=result)}
    )


@router.post("/ai/save")
async def ai_save(request: Request):
    """Save the run's answers in one go: the ticked ones as categories, the rest as best guesses."""
    f = await request.form()
    ticked = {int(str(x)) for x in f.getlist("g") if str(x).isdigit()}
    applied, suggested = engine.save(ticked)
    msg = f"Saved: {applied} line{'s' if applied != 1 else ''} given the AI's category"
    msg += f", {suggested} kept as its best guess for the Inbox." if suggested else "."
    return _back(str(f.get("next", "/ai")), msg)


@router.post("/ai/discard")
async def ai_discard(request: Request):
    f = await request.form()
    engine.discard()
    return _back(str(f.get("next", "/ai")), "Dropped the AI's answers. Nothing was changed.")


@router.post("/ai/run")
async def ai_run(request: Request):
    f = await request.form()
    started = engine.pending_groups() > 0 and engine.start_background()
    msg = "The local AI is reading the waiting payees; you'll see its answers before anything is saved."
    return _back(str(f.get("next", "/ai")), msg if started else "Nothing waiting.")
