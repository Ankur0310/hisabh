"""Local AI: set it up first (find Ollama, use a model you have, or download one), test it, run it."""

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from pfos.db.models import Category
from pfos.db.session import session_scope
from pfos.domain.types import TXN_TYPES
from pfos.tagging import engine, local_ai
from pfos.web.routes.train import teach_context
from pfos.web.routes.transactions import IN_TYPES, OUT_TYPES, setas_options
from pfos.web.templating import templates

router = APIRouter()
BACKS = ("/ai", "/welcome/read", "/inbox")


def _back(nxt: str, msg: str = "") -> RedirectResponse:
    base = nxt if nxt in BACKS else "/ai"
    return RedirectResponse(base + (f"?msg={quote(msg)}" if msg else ""), status_code=303)


def knowledge() -> dict:
    """What the AI starts with on this computer: rules first, then examples (see tagging.starter)."""
    from sqlalchemy import func, select

    from pfos.db.models import Rule, Transaction
    from pfos.tagging import ai, builtin_rules, starter

    with session_scope() as s:
        _, exp, inc = engine._cat_maps(s)
        own = len(engine._examples(s, {c.id: c for c in s.scalars(select(Category))}))
        rules = s.scalar(select(func.count()).select_from(Rule).where(Rule.is_enabled.is_(True))) or 0
        imported = (
            s.scalar(select(func.count()).select_from(Transaction).where(Transaction.import_id.is_not(None))) or 0
        )
        auto = (
            s.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(
                    Transaction.import_id.is_not(None),
                    Transaction.review_status != "needs_review",
                    Transaction.txn_type != "unclassified",
                )
            )
            or 0
        )
    return {
        "auto_pct": round(100 * auto / imported) if imported else None,
        "builtin": len(builtin_rules.RULES) + len(builtin_rules.CARD_RULES),
        "common": len(starter.examples(set(exp) | set(inc))),
        "own": own,
        "rules": rules,
        "facts": len(ai.facts()),
    }


def panel_context(test: dict | None = None) -> dict:
    setup = local_ai.state()
    pending = engine.pending_groups() if setup.ready else 0
    setas = None
    if engine.PROPOSALS:
        with session_scope() as s:
            setas = setas_options(s)
    return {
        "setup": setup,
        "pending": pending,
        "run": dict(engine.STATUS),
        "test": test,
        "proposals": engine.PROPOSALS,
        "setas": setas,
        "knows": knowledge(),
    }


def parse_choice(s, value: str, direction: str) -> tuple[str, int | None] | None:
    """A 'type|category' from the review table's dropdown, checked like the Transactions page does."""
    if "|" not in value:
        return None
    txn_type, cat = value.split("|", 1)
    allowed = (
        {"expense", "fee", *(k for k, _ in OUT_TYPES)}
        if direction == "out"
        else {
            "income",
            "refund",
            *(k for k, _ in IN_TYPES),
        }
    )
    if txn_type not in allowed or txn_type not in TXN_TYPES:
        return None
    kind = TXN_TYPES[txn_type].category_kind
    if not kind:
        return txn_type, None
    c = s.get(Category, int(cat)) if cat.isdigit() else None
    return (txn_type, c.id) if c is not None and c.kind == kind else None


@router.get("/ai")
def ai_page(request: Request, msg: str = ""):
    return templates.TemplateResponse(
        request, "ai.html", {"active": "/ai", "msg": msg, "back": "/ai", **panel_context(), **teach_context()}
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
    from pfos.tagging.similar import DOWNLOAD

    if name not in (local_ai.BIG[0], local_ai.SMALL[0], DOWNLOAD[0]):
        return _back(nxt, "Pick one of the suggested models.")
    started = local_ai.start_pull(name, chat=name != DOWNLOAD[0])
    return _back(nxt, f"Downloading {name}." if started else "A download is already running.")


@router.post("/ai/test")
async def ai_test(request: Request):
    with session_scope() as s:
        _, exp, inc = engine._cat_maps(s)
    result = local_ai.try_it(exp, inc)
    return templates.TemplateResponse(
        request, "ai.html", {"active": "/ai", "msg": "", "back": "/ai", **panel_context(test=result), **teach_context()}
    )


@router.post("/ai/save")
async def ai_save(request: Request):
    """Save the run's answers in one go: the ticked ones as categories, the rest as best guesses."""
    f = await request.form()
    ticked = {int(str(x)) for x in f.getlist("g") if str(x).isdigit()}
    by_gid = {p["gid"]: p for p in engine.PROPOSALS}
    choices = {}
    with session_scope() as s:
        for gid in ticked:
            p = by_gid.get(gid)
            pick = parse_choice(s, str(f.get(f"c_{gid}", "")), p["dir"]) if p else None
            if pick is not None:
                choices[gid] = pick
    r = engine.save(ticked, choices)
    msg = f"Saved {r['applied']} line{'s' if r['applied'] != 1 else ''}"
    if r["rules"]:
        msg += f" and {r['rules']} payee rule{'s' if r['rules'] != 1 else ''} for next time"
    if r["changed"]:
        msg += f" ({r['changed']} with your own answer)"
    if r["similar"]:
        msg += f"; the rules also sorted {r['similar']} older line{'s' if r['similar'] != 1 else ''}"
    msg += f". {r['suggested']} kept as the AI's best guess for the Inbox." if r["suggested"] else "."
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
