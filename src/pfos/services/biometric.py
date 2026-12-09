"""Unlock with a fingerprint instead of typing the PIN (D91).

Your PIN stays the key to your data (it unlocks the vault: saved passwords and the like), so a fingerprint
can't replace it, only bring it back. Each place keeps your PIN locked by something only your finger opens:

- Phone: the PIN is encrypted with a key in Android's secure hardware that works only right after you touch
  the sensor (Biometric.java). Android drops the key if fingerprints change.
- Laptop: Touch ID (or Windows Hello) through the browser's passkeys. A passkey made for this app gives back a
  secret only after your finger (WebAuthn's PRF extension); the PIN is kept encrypted with that secret, and the
  secret itself is never stored. Browsers without PRF can't do this safely, so the page says so and keeps the PIN.

Turning it on always needs the PIN once. The PIN is still asked after too many tries, and works everywhere.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from datetime import date

from cryptography.fernet import Fernet, InvalidToken

from pfos import config, security, settings_store

TOUCH_KEYS = "touch_keys"  # [{"id", "salt", "wrapped", "name", "added"}] (laptop passkeys)
_pending: dict[str, tuple[str, float]] = {}  # challenge -> (salt, when): enrolments in progress
CHALLENGE_SECONDS = 300


class NotOn(Exception):
    pass


# ------------------------------------------------------------------ phone
def _phone():
    if config.DEVICE != "phone":
        return None
    try:
        from java import jclass

        return jclass("in.hisabh.phone.Biometric")
    except Exception:  # noqa: BLE001 — an older app without fingerprint support
        return None


def phone_state() -> dict:
    b = _phone()
    if b is None:
        return {"available": False, "on": False, "why": "unavailable"}
    status = str(b.status())
    return {"available": status == "ok", "on": bool(b.isEnrolled()), "why": status}


def phone_on(pin: str) -> None:
    """Check the PIN, then ask for a touch and keep the PIN behind it. Raises ValueError with what to do."""
    b = _phone()
    if b is None:
        raise ValueError("This app version can't use the fingerprint. Update the app.")
    if not security.verify_pin(pin, settings_store.get("pin_hash", "") or ""):
        raise ValueError("That's not your PIN.")
    why = str(b.status())
    if why == "none_enrolled":
        raise ValueError("Add a fingerprint in Android's settings first (Security > Fingerprint).")
    if why != "ok":
        raise ValueError("This phone has no fingerprint sensor hisabh can use.")
    err = str(b.enroll(pin) or "")
    if err:
        raise ValueError(err)


def phone_off() -> None:
    b = _phone()
    if b is not None:
        b.forget()


def phone_pin() -> str:
    """Ask for a touch; the PIN, or NotOn / ValueError with what happened."""
    b = _phone()
    if b is None or not b.isEnrolled():
        raise NotOn("Fingerprint unlock isn't on.")
    try:
        return str(b.unlock())
    except Exception as e:  # noqa: BLE001 — Android's message: cancelled, too many tries, fingerprints changed
        raise ValueError(str(e).split(":", 1)[-1].strip() or "Fingerprint didn't work.") from None


# ------------------------------------------------------------------ laptop (passkeys with PRF)
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _keys() -> list[dict]:
    try:
        return json.loads(settings_store.get(TOUCH_KEYS, "") or "[]")
    except ValueError:
        return []


def _fernet(prf: bytes, salt: str) -> Fernet:
    key = hashlib.sha256(b"hisabh touch unlock\0" + salt.encode() + b"\0" + prf).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def touch_state() -> dict:
    return {"keys": [{"id": k["id"], "name": k.get("name", ""), "added": k.get("added", "")} for k in _keys()]}


def touch_begin() -> dict:
    """What the browser needs to make a passkey for this app on this computer."""
    now = time.time()
    for c, (_, t) in list(_pending.items()):
        if now - t > CHALLENGE_SECONDS:
            del _pending[c]
    challenge, salt = _b64(secrets.token_bytes(32)), _b64(secrets.token_bytes(32))
    _pending[challenge] = (salt, now)
    owner = settings_store.get("owner_name", "") or "you"
    return {
        "challenge": challenge,
        "salt": salt,
        "rp": {"id": "localhost", "name": "hisabh"},
        "user": {"id": _b64(hashlib.sha256(b"hisabh-owner").digest()), "name": owner, "displayName": owner},
        "exclude": [k["id"] for k in _keys()],
    }


def touch_finish(challenge: str, cred_id: str, prf: str, pin: str, name: str = "") -> None:
    """Keep the PIN encrypted with the passkey's secret. Raises ValueError with what to do."""
    got = _pending.pop(challenge, None)
    if got is None or time.time() - got[1] > CHALLENGE_SECONDS:
        raise ValueError("That took too long. Try again.")
    if not security.verify_pin(pin, settings_store.get("pin_hash", "") or ""):
        raise ValueError("That's not your PIN.")
    try:
        secret = _unb64(prf)
        _unb64(cred_id)
    except (ValueError, TypeError):
        raise ValueError("The browser didn't give back what's needed.") from None
    if len(secret) < 32:
        raise ValueError("This browser can't unlock with a fingerprint safely. Use the PIN, or try Chrome or Safari.")
    salt = got[0]
    keys = [k for k in _keys() if k["id"] != cred_id]
    keys.append(
        {
            "id": cred_id,
            "salt": salt,
            "wrapped": _fernet(secret, salt).encrypt(pin.encode()).decode(),
            "name": (name or "Fingerprint on this computer")[:60],
            "added": date.today().isoformat(),
        }
    )
    settings_store.set(TOUCH_KEYS, json.dumps(keys))


def touch_options() -> dict:
    """For the unlock page: which passkeys, and the salt each one's secret is asked with."""
    return {
        "challenge": _b64(secrets.token_bytes(32)),
        "rp": "localhost",
        "keys": [{"id": k["id"], "salt": k["salt"]} for k in _keys()],
    }


def touch_pin(cred_id: str, prf: str) -> str:
    key = next((k for k in _keys() if k["id"] == cred_id), None)
    if key is None:
        raise NotOn("This fingerprint isn't set up for hisabh. Use your PIN.")
    try:
        return _fernet(_unb64(prf), key["salt"]).decrypt(key["wrapped"].encode()).decode()
    except (InvalidToken, ValueError, TypeError):
        raise ValueError("That fingerprint didn't unlock hisabh. Use your PIN.") from None


def touch_forget(cred_id: str | None = None) -> None:
    keys = [k for k in _keys() if cred_id is not None and k["id"] != cred_id]
    settings_store.set(TOUCH_KEYS, json.dumps(keys))


def rekey(new_pin: str) -> None:
    """After a PIN change the saved fingerprints still hold the old PIN: they can't be re-wrapped without the
    finger, so they're turned off (turn them on again with the new PIN)."""
    touch_forget()
    phone_off()
