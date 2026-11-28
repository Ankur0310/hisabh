"""Train the AI (D69): 5–10 payees at a time, biggest money first; ✓ correct / ✗ change / skip; a local-AI chat
to explain things in your own words. Everything stays on this laptop."""

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select

from pfos import settings_store
from pfos.db.models import Category, Transaction
from pfos.db.session import session_scope
from pfos.tagging import ai, engine, learned, train
from pfos.web.routes.review import NEW_TYPES, _new_category, _parents
from pfos.web.routes.transactions import _apply_setas, setas_options
from pfos.web.templating import templates

router = APIRouter()


def _go(msg: str, n: int = 8):
    return RedirectResponse(f"/train?n={n}&msg={quote(msg)}", status_code=303)


def learning_mode() -> bool:
    return engine.threshold() > 1


@router.get("/train")
def train_page(request: Request, n: int = 8, msg: str = "", show: str = ""):
    n = max(5, min(10, n))
    sk = train.skipped()
    with session_scope() as s:
        allg = train.groups(s)
        live = {g["gid"] for g in allg}
        if sk - live:  # decided elsewhere → forget the skip
            sk &= live
            train.set_skipped(sk)
        gs = [g for g in allg if (g["gid"] in sk) == (show == "skipped")]
        return templates.TemplateResponse(
            request,
            "train.html",
            {
                "show": show,
                "n_skipped": len(sk),
                "active": "/train",
                "cards": gs[:n],
                "left": len(allg),
                "left_txns": sum(g["count"] for g in allg),
                "n": n,
                "msg": msg,
                "setas": setas_options(s),
                "parents": _parents(s),
                "report": train.report(),
                "facts": train.facts(),
                "learning": learning_mode(),
                "small_limit": settings_store.get("small_spend_limit", "500"),
                "threshold": engine.threshold(),
                "ai_status": dict(engine.STATUS),
            },
        )


@router.post("/train")
async def train_save(request: Request):
    f = await request.form()
    n = int(f.get("n", 8) or 8)
    done = changed = similar = skipped = 0
    records = []  # written after the session commits (no write-lock clash)
    skip_gids, done_gids = set(), set()
    with session_scope() as s:
        cats = {c.id: c for c in s.scalars(select(Category))}
        upi = s.scalar(select(Category.id).where(Category.name == "UPI Payment", Category.parent_id.is_(None)))
        # D71: "this one only" changes on single rows inside a card — applied first, never remembered
        singles = set()
        for k, v in f.items():
            if k.startswith("row_") and k[4:].isdigit() and v and "|" in v:
                t = s.get(Transaction, int(k[4:]))
                if t and t.tag_source not in ("owner", "manual") and _apply_setas(s, t, v):
                    t.ai_suggestion = ""
                    singles.add(t.id)
        s.flush()
        for i in sorted({k.split("_", 1)[1] for k in f.keys() if k.startswith("v_")}):
            verdict = f.get(f"v_{i}", "skip")
            if verdict == "skip":
                skipped += 1
                if f.get(f"gid_{i}"):
                    skip_gids.add(f.get(f"gid_{i}"))
                continue
            value = f.get(f"s_{i}", "") if verdict == "ok" else f.get(f"c_{i}", "")
            if verdict == "change" and value in NEW_TYPES:  # D70: "+ New category…" on a card
                value = _new_category(s, value, f.get(f"nc_{i}", ""), f.get(f"np_{i}", "")) or ""
                cats = {c.id: c for c in s.scalars(select(Category))}
            if "|" not in value or value.startswith("unclassified|") or (verdict == "ok" and value == f"expense|{upi}"):
                skipped += 1  # "not classified" / the UPI default can't be "correct" (D73)
                continue
            ids = [int(x) for x in f.get(f"ids_{i}", "").split(",") if x.isdigit() and int(x) not in singles]
            first = None
            for tid in ids:
                t = s.get(Transaction, tid)
                if not t or t.review_status == "reviewed" or t.tag_source in ("owner", "manual"):
                    continue
                if not _apply_setas(s, t, value):
                    if f"{t.txn_type}|{t.category_id or ''}" != value:
                        continue  # not possible for this direction
                    t.review_status, t.tag_source, t.tag_confidence = "reviewed", "owner", 1.0
                t.ai_suggestion = ""
                first = first or t
            if not first:
                skipped += 1
                continue
            s.flush()
            if f.get(f"r_{i}") == "1":
                similar += learned.learn(s, first)
            st, sc = value.split("|", 1)
            records.append(
                (
                    f.get(f"src_{i}", "default"),
                    verdict == "ok",
                    f.get(f"lbl_{i}", "")
                    if verdict == "ok"
                    else train._label(st, int(sc) if sc.isdigit() else None, cats),
                )
            )
            done += 1
            changed += verdict == "change"
            done_gids.add(f.get(f"gid_{i}", ""))
    for rec in records:
        train.record(*rec)
    sk = train.skipped()
    if skip_gids or done_gids & sk:
        train.set_skipped((sk | skip_gids) - done_gids)
    msg = f"Saved {done} payee(s) ({changed} corrected)." + (
        f" {len(singles)} single row(s) changed." if singles else ""
    )
    msg = (
        msg
        + (f" Rules also tagged {similar} similar." if similar else "")
        + (f" {skipped} skipped." if skipped else "")
    )
    if f.get("next") == "/inbox":
        return RedirectResponse("/inbox?msg=" + quote(msg), status_code=303)
    if f.get("show") == "skipped":
        return RedirectResponse(f"/train?n={n}&show=skipped&msg={quote(msg)}", status_code=303)
    return _go(msg + (" Skipped cards are under “Skipped”." if skipped else ""), n)


@router.post("/train/small")
async def train_small(request: Request):
    f = await request.form()
    raw = str(f.get("limit", "")).replace(",", "").replace("₹", "").strip() or "0"
    try:
        limit = max(0, min(5000, int(float(raw))))
    except ValueError:
        return _go("Enter a number like 500 (0 switches it off).")
    settings_store.set("small_spend_limit", str(limit))
    with session_scope() as s:
        n = learned.apply_small_spends(s)
    return _go(
        f"Small daily spends: UPI payments under ₹{limit} — {n} transaction(s) updated."
        if limit
        else f"Small daily spends switched off — {n} transaction(s) back to the default."
    )


@router.post("/train/unskip")
def train_unskip():
    n = len(train.skipped())
    train.set_skipped(set())
    return _go(f"{n} skipped card(s) are back in the list.")


@router.post("/train/mode")
async def train_mode(request: Request):
    f = await request.form()
    if f.get("learning") == "1":
        if not learning_mode():
            settings_store.set("ai_threshold_prev", str(engine.threshold()))
        settings_store.set("ai_threshold", "1.01")
        msg = "Learning mode on: the AI only suggests; nothing is tagged without you."
    else:
        settings_store.set("ai_threshold", settings_store.get("ai_threshold_prev", "0.85") or "0.85")
        msg = f"Learning mode off: the AI tags on its own when ≥ {engine.threshold():.0%} sure."
    return _go(msg)


@router.post("/train/recheck")
def train_recheck():
    started = engine.start_background(recheck=True)
    return _go(
        "The local AI is re-checking everything you haven't decided (only suggestions; your tags never "
        "change). Cards update as it goes."
        if started
        else "The AI is already running."
    )


@router.post("/train/chat")
async def train_chat(request: Request):
    body = await request.json()
    msg = str(body.get("message", ""))[:800]
    keys = body.get("cards", [])[:10]
    with session_scope() as s:
        gs = {g["gid"]: g for g in train.groups(s)}
        cards = []
        for c in keys:
            g = gs.get(c.get("gid"))
            if g:
                cards.append(
                    {
                        "card": c.get("i"),
                        "payee": g["name"],
                        "money": g["dir"],
                        "times": g["count"],
                        "total_rupees": round(g["total"] / 100),
                        "text": g["samples"][0] if g["samples"] else "",
                        "now": g["label"],
                        "payee_kind": g["kind"],
                    }
                )
        by_name, exp, inc = engine._cat_maps(s)
        try:
            res = ai.teach(msg, cards, exp, inc)
        except ai.AIUnavailable as e:
            return JSONResponse({"reply": str(e), "fact": "", "actions": []})
        actions = []
        for a in res["actions"]:
            card = next((c for c in cards if str(c["card"]) == str(a.get("card"))), None)
            if not card:
                continue
            v = engine._valid({**a, "confidence": 1}, card["money"], by_name, card["payee_kind"])
            if v:
                actions.append(
                    {
                        "card": card["card"],
                        "value": f"{v[0]}|{v[1] or ''}",
                        "label": train._label(v[0], v[1], {c.id: c for c in s.scalars(select(Category))}),
                    }
                )
    return JSONResponse({"reply": res["reply"] or "OK", "fact": res["fact"], "actions": actions})


@router.post("/train/fact")
async def train_fact(request: Request):
    f = await request.form()
    train.add_fact(f.get("fact", ""))
    return _go("Saved. The AI will use this fact from now on.")


@router.post("/train/fact/{i}/delete")
def train_fact_delete(i: int):
    train.delete_fact(i)
    return _go("Fact removed.")
