"""Build hisabh's starting layer from the finee dataset (Apache-2.0, synthetic Indian transactions).

    python3 tools/dev/build_layer.py private/datasets/finee

Reads train/valid/test.jsonl (download them with the command in docs or README) and writes:

  merchants/*.json                   — the UPI handles seen for each merchant (added, never removed)
  tests/fixtures/layer_eval.json     — statement lines made from the test split, with the right answers

The dataset itself stays in private/ (git ignores it). Every merchant must have a category in MAPPING
below: a merchant the dataset adds later stops the build until someone decides where it belongs.
Dataset: https://huggingface.co/datasets/Ranjit0034/finee-dataset (Apache License 2.0).
"""

from __future__ import annotations

import collections
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VPA = re.compile(r"(?:UPI-)?([A-Za-z0-9.\-_]{2,})@([A-Za-z]{2,})")

# merchant → (type, hisabh category or None). Decided by hand; the dataset's own labels are coarser.
FOOD, GROC, ONLINE = "Food Delivery", "Groceries & Quick Commerce", "Online Shopping"
HEALTH, MOBILE, POWER = "Health & Fitness", "Mobile & Internet", "Electricity"
SUBS, FUN, CABS, TRAVEL = "Subscriptions", "Entertainment", "Cabs", "Travel"
MAPPING: dict[str, tuple[str, str | None]] = {
    **{m: ("expense", FOOD) for m in ("Swiggy", "Zomato")},
    **{
        m: ("expense", GROC)
        for m in ("JioMart", "DMart", "Blinkit", "Spencer", "BigBasket", "Instamart", "Zepto", "Dunzo")
    },
    **{
        m: ("expense", ONLINE)
        for m in ("Snapdeal", "FirstCry", "Nykaa", "Shopsy", "Meesho", "Ajio", "Amazon", "Tata Cliq")
    },
    **{m: ("expense", ONLINE) for m in ("Flipkart", "Myntra")},
    **{
        m: ("investment", None)
        for m in (
            "Zerodha",
            "Angel One",
            "Groww",
            "HDFC Securities",
            "Paytm Money",
            "ICICI Direct",
            "5Paisa",
            "Upstox",
            "Dhan",
            "Motilal Oswal",
        )
    },
    **{m: ("expense", FUN) for m in ("PVR", "BookMyShow")},
    **{
        m: ("expense", SUBS)
        for m in (
            "Zee5",
            "Spotify",
            "Sony LIV",
            "JioCinema",
            "Hotstar",
            "Netflix",
            "Amazon Prime",
            "YouTube Premium",
        )
    },
    **{m: ("expense", CABS) for m in ("Rapido", "Uber", "BluSmart", "Ola")},
    **{m: ("expense", TRAVEL) for m in ("EaseMyTrip", "MakeMyTrip", "IRCTC", "Goibibo", "RedBus", "Cleartrip")},
    **{
        m: ("expense", HEALTH)
        for m in ("Apollo", "Medplus", "Cult.fit", "Lenskart", "Netmeds", "1mg", "Practo", "PharmEasy")
    },
    **{m: ("expense", MOBILE) for m in ("Airtel", "BSNL", "Jio", "Vi")},
    **{m: ("expense", POWER) for m in ("CESC", "BESCOM", "Tata Power")},
    **{m: ("expense", "Bills & Utilities") for m in ("Adani Gas", "IGL", "Mahanagar Gas")},
}
BANKS = [("YESB", "YESB0YBLUPI"), ("ICIC", "ICIC0DC0099"), ("HDFC", "HDFC0MERUPI"), ("SBIN", "SBIN0016209")]


def rows(folder: Path, split: str):
    for line in (folder / f"{split}.jsonl").open():
        m = json.loads(line)["messages"]
        try:
            out = json.loads(m[-1]["content"])
        except json.JSONDecodeError:
            continue
        if isinstance(out, dict):
            yield m[1]["content"].split("\n\n", 1)[-1], out


def collect(folder: Path) -> dict:
    handles: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for split in ("train", "valid"):
        for text, out in rows(folder, split):
            name = out.get("merchant")
            if out.get("is_p2m") is True and name:
                for loc, _h in VPA.findall(text):
                    handles[name][loc.lower()] += 1
                handles.setdefault(name, collections.Counter())
    missing = sorted(set(handles) - set(MAPPING))
    if missing:
        sys.exit(f"Add these merchants to MAPPING first: {', '.join(missing)}")
    return handles


def write_list(handles: dict) -> None:
    """Adds the UPI handles the dataset shows to the merchants/ files (by merchant name). A merchant the
    dataset has but merchants/ lacks stops the build: add it there first, with its category key."""
    files = sorted(p for p in (ROOT / "merchants").glob("*.json") if p.name not in ("schema.json", "gateways.json"))
    data = {p: json.loads(p.read_text()) for p in files}
    by_name = {e["name"]: e for d in data.values() for e in d["merchants"]}
    missing = sorted(set(handles) - set(by_name))
    if missing:
        sys.exit(f"Add these merchants to merchants/ first: {', '.join(missing)}")
    for name, seen in handles.items():
        e = by_name[name]
        e["handles"] = sorted(set(e["handles"]) | set(seen))
    for p, d in data.items():
        body = ",\n".join("  " + json.dumps(e, ensure_ascii=False) for e in d["merchants"])
        p.write_text('{"merchants": [\n' + body + "\n]}\n")


def narration(i: int, name: str, vpa: str, ref: str) -> str:
    code, ifsc = BANKS[i % len(BANKS)]
    form = i % 4
    if form == 0:  # SBI / IDFC style
        return f"UPI/DR/{ref}/{name.upper()}/{code}/{vpa}/UPI"
    if form == 1:  # HDFC style
        return f"UPI-{name.upper()}-{vpa}-{ifsc}-{ref}-PAYMENT"
    if form == 2:  # Kotak style: payee name only
        return f"UPI/{name.upper()}/{ref}/UPI"
    return f"UPI/DR/{ref}/{vpa.split('@')[0].upper()}/{code}/{vpa}/Pay"  # bank printed the handle only


def write_eval(folder: Path, handles: dict) -> None:
    rnd = random.Random(7)
    shops: dict[str, list] = collections.defaultdict(list)
    people: list = []
    for text, out in rows(folder, "test"):
        if "debited" not in text.lower() and "spent" not in text.lower():
            continue
        vpas = VPA.findall(text)
        amount = float(out.get("amount") or 0)
        if not vpas or amount <= 0:
            continue
        vpa = f"{vpas[0][0].lower()}@{vpas[0][1].lower()}"
        if out.get("is_p2m") is True and out.get("merchant") in MAPPING:
            shops[out["merchant"]].append((vpa, amount))
        elif out.get("is_p2m") is False and out.get("beneficiary"):
            people.append((out["beneficiary"], vpa, amount))
    cases = []
    i = 0
    for name in sorted(shops):
        txn_type, cat = MAPPING[name]
        for vpa, amount in rnd.sample(shops[name], min(4, len(shops[name]))):
            ref = str(500000000000 + i * 7919)
            cases.append(
                dict(
                    text=narration(i, name, vpa, ref),
                    dir="out",
                    amount=round(amount, 2),
                    kind="business",
                    type=txn_type,
                    category=cat,
                    merchant=name,
                )
            )
            i += 1
    for who, vpa, amount in rnd.sample(people, min(160, len(people))):
        ref = str(500000000000 + i * 7919)
        form = 2 if i % 4 == 3 else i % 4  # a person always has a name on the line
        cases.append(
            dict(
                text=narration(form, who, vpa, ref),
                dir="out",
                amount=round(amount, 2),
                kind="person",
                type=None,
                category=None,
                merchant=None,
            )
        )
        i += 1
    out = ROOT / "tests/fixtures/layer_eval.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(dict(source="finee-dataset test split (Apache-2.0)", cases=cases), indent=1) + "\n")
    print(f"{len(handles)} merchants, {len(cases)} test lines ({sum(c['kind'] == 'person' for c in cases)} people)")


if __name__ == "__main__":
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "private/datasets/finee")
    h = collect(folder)
    write_list(h)
    write_eval(folder, h)
