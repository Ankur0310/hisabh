"""Opening locked statements from your details.

Banks lock statements with a password built from things they know about you: your PAN, date of birth, the
first letters of your name, the last digits of your card or mobile number. Enter those details once (Settings or
the Gmail card) and hisabh tries the usual patterns. The one that opens a file is saved as a statement password,
so the next file from that bank opens at once.

The details are kept encrypted with your PIN (like saved statement passwords), stay on this device and are
never synced or shown again in full.
"""

from __future__ import annotations

import json
import re
from datetime import date

from pfos.db.models import Account, SavedPassword, Setting
from pfos.importers import files as F
from pfos.services import vault

DETAILS = "pw_details"  # encrypted JSON: name, dob (YYYY-MM-DD), pan, mobile
FIELDS = ("name", "dob", "pan", "mobile")


def _row(s) -> Setting | None:
    return s.get(Setting, DETAILS)


def load(s) -> dict:
    """Your details, decrypted ({} if none or the app is locked)."""
    row = _row(s)
    if not row or not row.value or not vault.is_unlocked():
        return {}
    try:
        data = json.loads(vault.decrypt(row.value))
    except Exception:  # noqa: BLE001 — saved with another PIN (a restored backup): as if none
        return {}
    return {k: str(data.get(k) or "") for k in FIELDS}


def clean(name: str = "", dob: str = "", pan: str = "", mobile: str = "") -> dict:
    """Check and tidy what was typed. Raises ValueError saying what's wrong."""
    name = re.sub(r"\s+", " ", name or "").strip()
    pan = re.sub(r"\s+", "", pan or "").upper()
    mobile = re.sub(r"\D", "", mobile or "")[-10:]
    dob = (dob or "").strip()
    if pan and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
        raise ValueError("A PAN has 5 letters, 4 digits and a letter, like ABCDE1234F.")
    if mobile and len(mobile) != 10:
        raise ValueError("Enter the 10-digit mobile number your bank has.")
    if dob:
        try:
            if date.fromisoformat(dob) >= date.today():
                raise ValueError
        except ValueError:
            raise ValueError("Enter your date of birth.") from None
    if not any((name, dob, pan, mobile)):
        raise ValueError("Enter at least one detail.")
    return {"name": name, "dob": dob, "pan": pan, "mobile": mobile}


def save(s, details: dict) -> None:
    if not vault.is_unlocked():
        raise ValueError("Unlock hisabh with your PIN first.")
    text = vault.encrypt(json.dumps(details))
    row = _row(s)
    if row:
        row.value = text
    else:
        s.add(Setting(key=DETAILS, value=text))


def forget(s) -> None:
    row = _row(s)
    if row:
        row.value = ""


def summary(s) -> dict:
    """Which details are saved, shown masked (never in full)."""
    d = load(s)
    pan = d.get("pan", "")
    mobile = d.get("mobile", "")
    return {
        "saved": any(d.values()),
        "name": d.get("name", ""),
        "dob": bool(d.get("dob")),
        "pan": f"•••••{pan[-5:]}" if pan else "",
        "mobile": f"••••••{mobile[-4:]}" if mobile else "",
    }


def secret_rows(s) -> list:
    """For a PIN change: the details row, shaped like a saved password."""
    from pfos.mail.auto import SecretRef

    row = _row(s)
    return [SecretRef(row)] if row and row.value else []


# ------------------------------------------------------------------ the usual patterns
def candidates(d: dict, last4s: list[str]) -> list[str]:
    """Passwords Indian banks, cards and brokers commonly use, built from your details (most common first)."""
    out: list[str] = []
    pan, mobile = d.get("pan", ""), d.get("mobile", "")
    letters = re.sub(r"[^A-Za-z]", "", (d.get("name", "").split() or [""])[0])
    n4 = letters[:4]
    dates: list[str] = []
    if d.get("dob"):
        b = date.fromisoformat(d["dob"])
        dates = [f"{b:%d%m}", f"{b:%d%m%Y}", f"{b:%d%m%y}", f"{b:%Y%m%d}", f"{b:%d%b%Y}".upper(), f"{b:%Y}"]
    if pan:
        out += [pan, pan.lower()]
    for name in dict.fromkeys((n4.upper(), n4.lower(), n4.capitalize())) if n4 else ():
        out += [name + x for x in dates]
    out += dates[:4]
    for last4 in last4s:
        out += [x + last4 for x in dates[:3]] + [last4 + x for x in dates[:3]]
        if n4:
            out += [n4.upper() + last4, n4.lower() + last4]
    if mobile:
        out.append(mobile)
        for x in dates[:3]:
            out += [mobile[-4:] + x, mobile[-5:] + x]
        if n4:
            out += [n4.upper() + mobile[-4:], n4.lower() + mobile[-4:]]
    if pan and dates:
        out += [pan + dates[1], pan.lower() + dates[1]]
    return list(dict.fromkeys(p for p in out if p))  # each once, in order


def open_with_details(s, name: str, data: bytes, account_id: int | None) -> tuple[F.OpenedFile, str] | None:
    """Try the usual patterns. On success: the opened file, and the password (saved for next time)."""
    d = load(s)
    if not any(d.values()):
        return None
    from sqlalchemy import select

    last4s = sorted({a.last4 for a in s.scalars(select(Account)) if a.last4})
    for pw in candidates(d, last4s):
        try:
            opened = F.open_file(name, data, pw)
        except (F.WrongPassword, F.PasswordRequired):
            continue
        except Exception:  # noqa: BLE001 — not a file we can open at all
            return None
        s.add(SavedPassword(account_id=account_id, ciphertext=vault.encrypt(pw)))
        s.flush()
        return opened, pw
    return None
