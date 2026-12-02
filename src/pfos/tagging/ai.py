"""Local AI client (Ollama on 127.0.0.1 only — D43). Only statement text, amount and direction are sent."""

import json
import re
import urllib.request
from urllib.parse import urlparse

from pfos import settings_store

HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5:7b"
TIMEOUT = 600


class AIUnavailable(Exception):
    pass


def _assert_local(url: str):
    if urlparse(url).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise AIUnavailable("Refusing to send data to a non-local AI server.")


def _call(path, payload=None, timeout=TIMEOUT):
    url = HOST + path
    _assert_local(url)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        raise AIUnavailable(f"Local AI (Ollama) isn't reachable: {e}. Open the Ollama app and try again.") from e


def model() -> str:
    return settings_store.get("ai_model", DEFAULT_MODEL)


def status() -> dict:
    try:
        tags = _call("/api/tags", timeout=5)
    except AIUnavailable as e:
        return {"ok": False, "error": str(e), "models": []}
    models = [m["name"] for m in tags.get("models", [])]
    want = model()
    have = any(m == want or m.split(":")[0] == want.split(":")[0] and m.startswith(want) for m in models)
    return {
        "ok": have,
        "models": models,
        "model": want,
        "error": "" if have else f"Model {want} isn't downloaded. Run: ollama pull {want}",
    }


SYSTEM = (
    "You categorise Indian bank, UPI and credit card transactions for a private personal finance app. "
    "Reply with JSON only. Be conservative: if unsure, give low confidence."
)


def facts() -> list:
    """D69: things the owner taught the AI in the Train chat ('Yogesh K is my landlord')."""
    try:
        v = json.loads(settings_store.get("owner_facts", "[]") or "[]")
        return [str(x) for x in v if str(x).strip()][:60]
    except (ValueError, TypeError):
        return []


def build_prompt(items: list, keys: list, examples: list | None = None) -> str:
    """keys: [(key, label, about)], the closed list the model picks from (Parakh taxonomy, spending keys)."""
    shots = ""
    known = facts()
    if known:
        shots += "Facts the owner told you (always follow them):\n" + "\n".join(f"- {f}" for f in known) + "\n"
    own = [e for e in examples or [] if not e.get("common")]
    common = [{k: v for k, v in e.items() if k != "common"} for e in examples or [] if e.get("common")]
    if own:
        shots += (
            "How the owner tagged similar transactions before (follow the same patterns; these are their "
            "own decisions):\n" + "\n".join(json.dumps(e, ensure_ascii=False) for e in own) + "\n"
        )
    if common:
        shots += (
            "How common Indian merchants and kinds of money are usually sorted (the owner's own decisions "
            "above win when they differ):\n" + "\n".join(json.dumps(e, ensure_ascii=False) for e in common) + "\n"
        )
    menu = "\n".join(f"{k}: {label}" + (f" (e.g. {about})" if about else "") for k, label, about in keys)
    return shots + (
        "Categories. Answer only with keys from this list, written exactly:\n" + menu + "\n"
        "Every item is money paid OUT to a shop or business the app could not place by itself. Payments to "
        "people and money coming in are never sent to you.\n"
        "Rules:\n"
        "- Recognise the merchant behind the text (UPI handles and short names: 'goindigo' = IndiGo airline, "
        "'Make My' = MakeMyTrip, 'Trends' = clothing store, 'Wintwealth'/'Groww' = investment). Pick the most "
        "specific key that fits.\n"
        "- 'note', when given, is what the payer typed when paying ('Book', 'Rent', 'Fees', 'Medicine'). It "
        "often says what was bought, so weigh it strongly; but banks cut it short, so 'Book' may be a book or "
        "a booking (tickets, hotel, class): pick the key that fits the note and the shop name together.\n"
        "- 'hint', when given, is the type of the nearest shop the app knows. It can be wrong: use it only when "
        "the name agrees.\n"
        "- Give your two most likely keys, best first, each with a confidence from 0 to 1 (together at most 1). "
        "0.9 or more only when the shop is obvious; 0.5 to 0.7 for a reasonable guess; below 0.5 when guessing.\n"
        "- 'reason': why the first key, in 12 words or fewer, plain English.\n"
        'Return {"results": [{"id": 0, "keys": [{"key": "health.pharmacy", "confidence": 0.8}, '
        '{"key": "health.other", "confidence": 0.1}], "reason": "chemist in the shop name"}]}.\n'
        "Items:\n" + "\n".join(json.dumps(i, ensure_ascii=False) for i in items)
    )


def _json(out: dict) -> object:
    text = (out.get("message") or {}).get("content", "") or out.get("response", "")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else {}


def classify(items: list, keys: list, examples: list | None = None) -> list:
    """items: [{id, amount, text, account, count, hint?}] -> [{id, keys: [{key, confidence}], reason}].
    examples: the owner's own past decisions most like these items, then common ones (D60)."""
    payload = {
        "model": model(),
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": build_prompt(items, keys, examples)},
        ],
    }
    data = _json(_call("/api/chat", payload))
    res = data.get("results") if isinstance(data, dict) else data
    return res if isinstance(res, list) else []


TEACH = (
    "You help the owner of a private personal finance app teach you how to categorise their transactions. "
    "They write in English or Hinglish. Reply with JSON only."
)


def teach(message: str, cards: list, expense_cats: list, income_cats: list) -> dict:
    """D69: owner's chat message about the cards on screen → a short reply, an optional fact to remember for
    future tagging, and proposed changes per card. Nothing is applied until the owner saves."""
    prompt = (
        "Allowed EXPENSE categories: " + "; ".join(expense_cats) + "\n"
        "Allowed INCOME categories: " + "; ".join(income_cats) + "\n"
        "Types for money OUT: expense, fee, transfer, investment, lent. Types for money IN: income, refund, transfer, "
        "investment_withdrawal, lent_repayment, borrowed.\n"
        "Cards on screen (one payee each):\n" + "\n".join(json.dumps(c, ensure_ascii=False) for c in cards) + "\n"
        f"Owner says: {message}\n"
        'Return {"reply": short answer in the owner\'s language, '
        '"fact": one short sentence worth remembering for future tagging (e.g. \'YOGESH K is my landlord: payments are '
        "Rent & Housing') or null, "
        '"actions": [{"card": card number, "type": type, "category": exact category name or null}] for cards '
        "the message is about (empty if none)}."
    )
    payload = {
        "model": model(),
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [{"role": "system", "content": TEACH}, {"role": "user", "content": prompt}],
    }
    out = _call("/api/chat", payload, timeout=180)
    text = (out.get("message") or {}).get("content", "") or out.get("response", "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0)) if m else {}
    if not isinstance(data, dict):
        data = {}
    acts = data.get("actions") if isinstance(data.get("actions"), list) else []
    fact = data.get("fact")
    return {
        "reply": str(data.get("reply") or "")[:600],
        "fact": str(fact)[:200] if fact else "",
        "actions": [a for a in acts if isinstance(a, dict)],
    }
