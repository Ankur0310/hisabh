#!/usr/bin/env python3
"""
Checks that the local AI works and stays on this laptop.

- Talks only to Ollama on 127.0.0.1 (this computer). No other network calls.
- Uses MADE-UP sample transactions, not your data.
- Uses only Python's standard library (nothing to install).
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

HOST = "http://127.0.0.1:11434"  # localhost only, by design
HERE = Path(__file__).resolve().parent
MODEL = (HERE / "model.txt").read_text().strip() if (HERE / "model.txt").exists() else "llama3.2:3b"

CATEGORIES = [
    "Food & Dining",
    "Groceries",
    "Shopping",
    "Transport",
    "Bills & Utilities",
    "Rent",
    "Salary",
    "Investment",
    "Transfer",
    "Entertainment",
    "Health",
    "UPI Payment",
]

SAMPLES = [  # fake examples in typical Indian statement style
    "UPI/DR/412345678901/SWIGGY/YESB/swiggy@ybl/Payment",
    "UPI/DR/412345678902/BLINKIT/HDFC/blinkit@hdfcbank",
    "NEFT CR-ACME TECH PVT LTD-SALARY NOV",
    "ACH D- INDMONEY SIP-MUTUAL FUND",
    "UPI/DR/412345678903/RAHUL SHARMA/SBIN/rahul123@oksbi",
]


def call(path, payload=None, timeout=300):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(HOST + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main():
    print(f"1. Checking Ollama on {HOST} ...")
    try:
        models = [m["name"] for m in call("/api/tags").get("models", [])]
    except Exception:
        sys.exit("   Ollama is not running. Open the Ollama app (or run: ollama serve) and try again.")
    print(f"   OK. Installed models: {', '.join(models) or 'none'}")
    if not any(m.startswith(MODEL.split(":")[0]) for m in models):
        sys.exit(f"   Model {MODEL} not found. Run: ./setup.sh {MODEL}")

    print(f"\n2. Tagging {len(SAMPLES)} made-up transactions with {MODEL} ...")
    for desc in SAMPLES:
        prompt = (
            "You categorize Indian bank transactions.\n"
            f"Allowed categories: {', '.join(CATEGORIES)}.\n"
            "If the payee looks like a person, not a business, use 'UPI Payment'.\n"
            'Reply only with JSON: {"category": "<one allowed category>", "confidence": <0 to 1>}\n'
            f"Transaction: {desc}"
        )
        t = time.time()
        out = call(
            "/api/generate",
            {"model": MODEL, "prompt": prompt, "stream": False, "format": "json", "options": {"temperature": 0}},
        )
        secs = time.time() - t
        try:
            ans = json.loads(out["response"])
            cat, conf = ans.get("category"), ans.get("confidence")
        except Exception:
            cat, conf = out.get("response", "").strip()[:40], "?"
        print(f"   {desc[:48]:<48} -> {cat} (confidence {conf}, {secs:.1f}s)")

    print("\nAll good. Local AI is working on this laptop only.")
    print("Privacy test: turn Wi-Fi off and run this again. It should still work.")


if __name__ == "__main__":
    main()
