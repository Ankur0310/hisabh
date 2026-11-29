"""How good is the starting layer? Scores the rules, the merchant list and the local AI on answers you know.

    uv run python tools/dev/ai_eval.py                # the dataset test lines (rules + merchant list)
    uv run python tools/dev/ai_eval.py --mine         # rows YOU tagged or reviewed: what a new install gets
    uv run python tools/dev/ai_eval.py --mine --ai    # ...plus the local AI on the rows the rules leave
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
    from pfos.tagging import ai, engine, starter
    from pfos.tagging.builtin_rules import SMALL, classify, owner_aliases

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
    if not use_ai or not left:
        return
    st = ai.status()
    if not st["ok"]:
        sys.exit(f"Local AI not ready: {st['error']}")
    pool = [(engine._words(e["text"]), e) for e in starter.examples(set(exp) | set(inc))]
    # one question per payee and direction, as the app asks (the latest row stands for the group)
    groups: dict[tuple, list] = collections.defaultdict(list)
    for t in left:
        groups[(t.counterparty_key or t.raw_narration[:40], t.direction)].append(t)
    reps = [max(g, key=lambda t: t.date) for g in groups.values()]
    limit = engine.threshold()
    tally = collections.Counter()
    aw: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    print(f"Asking {ai.model()} about {len(reps)} payees ({len(left)} rows), {engine.BATCH} at a time…")
    for i in range(0, len(reps), engine.BATCH):
        chunk = reps[i : i + engine.BATCH]
        items = [
            dict(
                id=j,
                dir=t.direction,
                amount=round(t.amount_paise / 100, 2),
                text=t.raw_narration[:160],
                account=kinds.get(t.account_id, "bank"),
                payee_kind=t.counterparty_kind or "unknown",
                count=len(groups[(t.counterparty_key or t.raw_narration[:40], t.direction)]),
            )
            for j, t in enumerate(chunk)
        ]
        found = ai.classify(items, exp, inc, engine._pick_examples(pool, items))
        res = {int(r["id"]): r for r in found if str(r.get("id", "")).isdigit()}
        for j, rep in enumerate(chunk):
            v = engine._valid(res.get(j, {}), rep.direction, by_name, items[j]["payee_kind"])
            if not v:
                continue
            sure = v[2] >= limit
            side = "people" if rep.counterparty_kind == "person" else "shops"
            tally[side, "payees"] += 1
            tally[side, "sure"] += sure
            for t in groups[(rep.counterparty_key or rep.raw_narration[:40], rep.direction)]:
                good = (v[0], v[1]) == (t.txn_type, t.category_id)
                tally[side, "rows"] += 1
                tally[side, "ok"] += good
                tally[side, "sure_rows"] += sure
                tally[side, "sure_ok"] += good and sure
                if not good:
                    aw[side][(truth(t), label(v[0], names.get(v[1]) if v[1] else None))] += 1
            if show and (v[0], v[1]) != (rep.txn_type, rep.category_id):
                print(f"  ai: {rep.raw_narration[:70]}  →  {names.get(v[1]) or v[0]}")
        print(f"  {min(i + engine.BATCH, len(reps))}/{len(reps)} payees", end="\r", flush=True)
    answered = tally["shops", "payees"] + tally["people", "payees"]
    print(f"AI answered {answered} of {len(reps)} payees" + " " * 20)
    for side, title in (("shops", "Shops and other payees"), ("people", "People (the app asks you about these)")):
        if not tally[side, "payees"]:
            continue
        print(f"{title}: {tally[side, 'payees']} payees")
        print(f"  rows right:                  {pct(tally[side, 'ok'], tally[side, 'rows'])}")
        print(f"  when sure (≥ {limit:.0%}), right:     {pct(tally[side, 'sure_ok'], tally[side, 'sure_rows'])}")
        for (a, b), n in aw[side].most_common(8):
            print(f"  {n:4d}  {a} → {b}")


def select_settings():
    from sqlalchemy import column, select, table

    t = table("settings", column("key"), column("value"))
    return select(t.c.key, t.c.value)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mine", action="store_true")
    p.add_argument("--ai", action="store_true")
    p.add_argument("--show", action="store_true")
    a = p.parse_args()
    mine(a.ai, a.show) if a.mine else dataset(a.show)
