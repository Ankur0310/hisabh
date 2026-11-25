"""PIN hashing (stdlib scrypt), session secret and simple lockout."""

import base64
import hashlib
import hmac
import os
import secrets
import time

from pfos import config, settings_store

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_pin(pin: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_pin(pin: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    actual = hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(actual, expected)


def is_setup_done() -> bool:
    return settings_store.get("pin_hash") is not None


def validate_new_pin(pin: str, confirm: str):
    if len(pin) < config.PIN_MIN_LENGTH:
        return f"PIN must be at least {config.PIN_MIN_LENGTH} characters."
    if pin != confirm:
        return "The two PINs don't match."
    return None


def session_secret() -> str:
    """Random secret stored in data/ (gitignored); created on first run."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.SECRET_PATH.exists():
        return config.SECRET_PATH.read_text().strip()
    secret = secrets.token_urlsafe(48)
    config.SECRET_PATH.write_text(secret)
    os.chmod(config.SECRET_PATH, 0o600)
    return secret


class Lockout:
    """Blocks login for a while after too many wrong PINs (in memory)."""

    def __init__(self):
        self.failures = 0
        self.locked_until = 0.0

    def seconds_left(self) -> int:
        return max(0, int(self.locked_until - time.time() + 0.999))

    def record_failure(self):
        self.failures += 1
        if self.failures >= config.MAX_PIN_ATTEMPTS:
            self.locked_until = time.time() + config.LOCKOUT_SECONDS
            self.failures = 0

    def reset(self):
        self.failures = 0
        self.locked_until = 0.0


lockout = Lockout()
