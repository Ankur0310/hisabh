"""How good is the starting layer? Scores the rules, the merchant list and the local AI on answers you know.

    uv run python tools/dev/ai_eval.py                # the dataset test lines (rules + merchant list)
    uv run python tools/dev/ai_eval.py --mine         # rows YOU tagged or reviewed: what a new install gets
    uv run python tools/dev/ai_eval.py --mine --ai    # ...plus the local AI on the rows the rules leave
    uv run python tools/dev/ai_eval.py --layers       # per Parakh layer, from the decision record: how many
                                                      # lines each layer sorted and how many you changed since
    add --show to print the misses (on this screen only)

--mine scores the layer as a brand-new user would get it: your own payee rules are left out on purpose,
so the number says how much the app knows before it has learned you. Nothing is written: the database is
opened read-only and the AI is the one on this laptop (Ollama). Set PFOS_DATA_DIR, as for the app, to
score another data folder.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

DEFAULT_RULES = {"UPI payment (default)", "No rule matched", "Card purchase (default)", "Card refund (choose category)"}


def pct(a: int, b: int) -> str:
    return f"{a}/{b} = {100 * a / b:.0f}%" if b else "0/0"


def dataset(show: bool) -> None:
    from pfos.tagging.builtin_rules import classify
    from pfos.tagging.counterparty import extract

    cases = json.loads((ROOT / "tests/fixtures/layer_eval.json").read_text())["cases"]
    ok, tot, misses = collections.Counter(), collections.Counter(), []
    for c in cases:
        k = extract(c["text"]).kind
        tot[c["kind"]] += 1
        ok[c["kind"]] += k == c["kind"]
        if c["kind"] == "business":
            r = classify(c["text"], c["dir"], int(c["amount"] * 100))
            good = (r.txn_type, r.category) == (c["type"], c["category"])
            tot["cat"] += 1
            ok["cat"] += good
            if not good:
                misses.append(f"{c['text']}  →  {r.category or r.txn_type}  (should be {c['category'] or c['type']})")
    print(f"Shop payments sorted right:  {pct(ok['cat'], tot['cat'])}")
    print(f"Shops seen as shops:         {pct(ok['business'], tot['business'])}")
    print(f"People seen as people:       {pct(ok['person'], tot['person'])}")
    if show:
        print("\n".join(misses))


def mine(use_ai: bool, show: bool) -> None:
    from sqlalchemy import create_engine, or_, select
    from sqlalchemy.orm import Session

    from pfos import config
    from pfos.db.models import Account, Category, Transaction
    from pfos.tagging import ai, engine, learned, similar, starter
    from pfos.tagging.builtin_rules import SMALL, classify, owner_aliases
    from pfos.tagging.counterparty import upi_note

    if not config.DB_PATH.exists():
        sys.exit(f"No database at {config.DB_PATH}")
    eng = create_engine(f"sqlite:///file:{config.DB_PATH}?mode=ro&uri=true")
    with Session(eng) as s:
        cats = {c.id: c for c in s.scalars(select(Category))}
        names = {c.id: c.full_name for c in cats.values()}
        kinds = {a.id: a.kind for a in s.scalars(select(Account))}
        setting = {k: v for k, v in s.execute(select_settings()).all()}
        aliases = owner_aliases(setting.get("owner_full_name") or setting.get("owner_name") or "")
        rows = list(
            s.scalars(
                select(Transaction).where(
                    Transaction.transfer_group_id.is_(None),
                    or_(Transaction.tag_source.in_(("owner", "manual")), Transaction.review_status == "reviewed"),
                    Transaction.txn_type != "unclassified",
                )
            )
        )
        rows = [t for t in rows if not t.splits]
        by_name, exp, inc = engine._cat_maps(s)
        menu, keymap = engine.ai_keys(s)
        known_shops = similar.merchant_answers(s)  # L6 also compares with the merchant database
    if not rows:
        sys.exit("No rows you tagged or reviewed yet.")

    def label(txn_type: str, cat: str | None) -> str:
        """'Food & Dining › Cafés & Snacks' for spending and income; 'refund: Cabs' or 'lent' otherwise."""
        if txn_type in ("expense", "income") and cat:
            return cat
        return f"{txn_type}: {cat}" if cat else txn_type

    def truth(t):
        return label(t.txn_type, names.get(t.category_id) if t.category_id else None)

    left, ok, parked, wrong = [], 0, 0, collections.Counter()
    for t in rows:
        r = classify(t.raw_narration, t.direction, t.amount_paise, aliases, kinds.get(t.account_id, "bank"))
        if r.rule in DEFAULT_RULES or r.txn_type == "unclassified":
            left.append(t)
            continue
        mine_cat = cats[t.category_id].name if t.category_id in cats else None
        if r.txn_type == t.txn_type and r.category == mine_cat:
            ok += 1
        elif r.category == SMALL:
            parked += 1  # the small-UPI bucket: in the app, your rule for that payee runs first
        else:
            wrong[(truth(t), label(r.txn_type, r.category))] += 1
            if show:
                print(f"  rules: {t.raw_narration[:70]}  →  {r.category or r.txn_type}")
    done = len(rows) - len(left)
    print(f"Your reviewed rows:            {len(rows)}")
    print(f"Sorted by rules + merchants:   {done} ({100 * done / len(rows):.0f}%)")
    print(f"  parked in {SMALL}:  {parked} (you sorted these further; your payee rules do that in the app)")
    print(f"  right, of the rest:          {pct(ok, done - parked)}")
    print(f"Left for the AI or for you:    {len(left)}")
    if wrong:
        print("Rules' most common misses (your answer → rule's answer):")
        for (a, b), n in wrong.most_common(8):
            print(f"  {n:4d}  {a} → {b}")
    people = [t for t in left if t.counterparty_kind == "person"]
    shops = [t for t in left if t.counterparty_kind != "person"]
    print(f"  people (the app asks you):   {len(people)} rows; not sent to the AI")
    print(f"  shops and others:            {len(shops)} rows")
    if not shops:
        return
    groups: dict[tuple, list] = collections.defaultdict(list)
    for t in shops:
        groups[(t.counterparty_key or t.raw_narration[:40], t.direction)].append(t)

    # your past answers, one per payee, as the app keeps them (each is scored against the OTHER payees)
    past, seen = [], set()
    for t in sorted(rows, key=lambda t: t.date, reverse=True):
        k = (t.counterparty_key or t.raw_narration[:40], t.direction)
        if k in seen:
            continue
        seen.add(k)
        if t.counterparty_kind == "person" or t.txn_type != "expense" or t.splits:
            continue
        if t.category_id in cats and cats[t.category_id].name == "UPI Payment":
            continue
        past.append(
            similar.Answer(
                k[0], t.counterparty_name or k[0], t.raw_narration or "", t.direction, t.txn_type, t.category_id
            )
        )

    def score(hits: dict) -> tuple[int, int]:
        ok_rows = sum(sum((t.txn_type, t.category_id) == ans for t in groups[g]) for g, ans in hits.items())
        return ok_rows, sum(len(groups[g]) for g in hits)

    # 1. fuzzy alias: your rule for a shop with a near-identical name
    fuzzy = {}
    for g in groups:
        a = next((a for a in past if a.direction == g[1] and learned.similar_key(g[0], a.key)), None)
        if a:
            fuzzy[g] = (a.txn_type, a.cat_id)
    r_ok, r_all = score(fuzzy)
    print(f"Near-identical shop names:     {len(fuzzy)} payees, rows right: {pct(r_ok, r_all)}")

    # 2. like your past answers, at several limits, to choose them from your data
    rest = [g for g in groups if g not in fuzzy]
    index = similar.Index(past + known_shops, similar.embed_model())
    print(f"Like your past answers ({index.model or 'letters only; download nomic-embed-text for meaning'}):")
    grid = (0.8, 0.84, 0.88, 0.92, 0.95) if index.kind == "embed" else (0.6, 0.7, 0.75, 0.8, 0.85)
    current = similar.LIMITS[index.kind]
    chosen: dict = {}
    for best in grid:
        lim = (best, best - 0.1, current[2])
        hits = {}
        for g in rest:
            rep = max(groups[g], key=lambda t: t.date)
            sug = index.suggest(rep.raw_narration, g[1], g[0], lim)
            if sug:
                hits[g] = (sug.txn_type, sug.cat_id)
        h_ok, h_all = score(hits)
        mark = "  ← now" if abs(best - current[0]) < 1e-9 else ""
        print(f"  best match ≥ {best:.2f}: {len(hits):4d} payees, rows right: {pct(h_ok, h_all)}{mark}")
        if mark:
            chosen = hits
    if not chosen:
        chosen = {
            g: (sug.txn_type, sug.cat_id)
            for g in rest
            if (sug := index.suggest(max(groups[g], key=lambda t: t.date).raw_narration, g[1], g[0]))
        }
    if show:
        for g, ans in chosen.items():
            t = groups[g][0]
            if (t.txn_type, t.category_id) != ans:
                print(f"  like: {t.raw_narration[:70]}  →  {names.get(ans[1]) or ans[0]}")
    ask = [g for g in rest if g not in chosen and g[1] == "out"]  # L7 is for spending only
    money_in = [g for g in rest if g not in chosen and g[1] == "in"]
    print(f"Money in, left for you:        {len(money_in)} payees ({sum(len(groups[g]) for g in money_in)} rows)")
    print(f"Left for the AI:               {len(ask)} payees ({sum(len(groups[g]) for g in ask)} rows)")
    if not use_ai or not ask:
        return
    st = ai.status()
    if not st["ok"]:
        sys.exit(f"Local AI not ready: {st['error']}")
    pool = [
        (engine._words(e["text"]), x)
        for e in starter.examples(set(exp) | set(inc))
        if (x := engine._key_example(e, keymap)) is not None
    ]
    limit = engine.threshold()
    tally: collections.Counter = collections.Counter()
    aw: collections.Counter = collections.Counter()
    print(f"Asking {ai.model()} about {len(ask)} payees, {engine.BATCH} at a time (starter examples only)…")
    for i in range(0, len(ask), engine.BATCH):
        chunk = ask[i : i + engine.BATCH]
        reps = [max(groups[g], key=lambda t: t.date) for g in chunk]
        items = []
        for j, (g, t) in enumerate(zip(chunk, reps)):
            hint = index.hint(t.raw_narration)
            items.append(
                dict(
                    id=j,
                    amount=round(t.amount_paise / 100, 2),
                    text=t.raw_narration[:160],
                    account=kinds.get(t.account_id, "bank"),
                    count=len(groups[g]),
                    **({"hint": hint} if hint else {}),
                    **({"note": nt} if (nt := upi_note(t.raw_narration)) else {}),
                )
            )
        found = ai.classify(items, menu, engine._pick_examples(pool, items))
        res = {int(r["id"]): r for r in found if str(r.get("id", "")).isdigit()}
        for j, (g, rep) in enumerate(zip(chunk, reps)):
            picks = engine._choices(res.get(j, {}), keymap, rep.direction, by_name, rep.counterparty_kind or "")
            if not picks:
                continue
            v = picks[0][:3]
            tally["second"] += len(picks) > 1 and (picks[1][0], picks[1][1]) == (rep.txn_type, rep.category_id)
            sure = v[2] >= limit
            tally["payees"] += 1
            tally["sure"] += sure
            for t in groups[g]:
                good = (v[0], v[1]) == (t.txn_type, t.category_id)
                tally["rows"] += 1
                tally["ok"] += good
                tally["sure_rows"] += sure
                tally["sure_ok"] += good and sure
                if not good:
                    aw[(truth(t), label(v[0], names.get(v[1]) if v[1] else None))] += 1
            if show and (v[0], v[1]) != (rep.txn_type, rep.category_id):
                print(f"  ai: {rep.raw_narration[:70]}  →  {names.get(v[1]) or v[0]}")
        print(f"  {min(i + engine.BATCH, len(ask))}/{len(ask)} payees", end="\r", flush=True)
    print(f"AI answered {tally['payees']} of {len(ask)} payees" + " " * 20)
    print(f"  rows right:                  {pct(tally['ok'], tally['rows'])}")
    print(f"  when sure (≥ {limit:.0%}), right:     {pct(tally['sure_ok'], tally['sure_rows'])}")
    print(f"  wrong first, right second:   {tally['second']} payees (one click on the review screen)")
    for (a, b), n in aw.most_common(8):
        print(f"  {n:4d}  {a} → {b}")


def layers() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from pfos import config
    from pfos.parakh.record import layer_report

    if not config.DB_PATH.exists():
        sys.exit(f"No database at {config.DB_PATH}")
    eng = create_engine(f"sqlite:///file:{config.DB_PATH}?mode=ro&uri=true")
    with Session(eng) as s:
        rep = layer_report(s)
    if not rep:
        sys.exit("No decisions recorded yet: import a statement with this version first.")
    print(f"{'layer':<26}{'lines':>7}{'auto':>7}{'sugg.':>7}{'parked':>8}{'checked':>9}  still right")
    for r in rep:
        right = "" if r["layer"] == "L8" else pct(r["same"], r["same"] + r["changed"])
        label = f"{r['layer']} {r['name']}"
        print(f"{label:<26}{r['lines']:>7}{r['auto']:>7}{r['suggested']:>7}{r['parked']:>8}{r['checked']:>9}  {right}")
    print("\nstill right = the line still says what the layer decided (you did not change it).")
    print("checked = lines you answered or edited yourself.")


def select_settings():
    from sqlalchemy import column, select, table

    t = table("settings", column("key"), column("value"))
    return select(t.c.key, t.c.value)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mine", action="store_true")
    p.add_argument("--ai", action="store_true")
    p.add_argument("--show", action="store_true")
    p.add_argument("--layers", action="store_true")
    a = p.parse_args()
    if a.layers:
        layers()
    else:
        mine(a.ai, a.show) if a.mine else dataset(a.show)
