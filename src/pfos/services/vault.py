"""Statement password vault.

Passwords are stored in the database encrypted (Fernet / AES) with a key derived from the app PIN.
The key exists only in memory after you unlock the app; locking or restarting the app forgets it.
"""

import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken

from pfos import settings_store

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)
_CHECK = b"pfos-vault-check"
_fernet: Fernet | None = None


def _derive(pin: str, salt: bytes) -> Fernet:
    key = hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)
    return Fernet(base64.urlsafe_b64encode(key))


def unlock(pin: str) -> None:
    """Called after a correct PIN. Creates the vault on first use."""
    global _fernet
    salt_b64 = settings_store.get("vault_salt")
    if not salt_b64:
        salt = os.urandom(16)
        settings_store.set("vault_salt", base64.b64encode(salt).decode())
        f = _derive(pin, salt)
        settings_store.set("vault_check", f.encrypt(_CHECK).decode())
        _fernet = f
        return
    f = _derive(pin, base64.b64decode(salt_b64))
    try:
        if f.decrypt(settings_store.get("vault_check", "").encode()) != _CHECK:
            raise InvalidToken
    except InvalidToken:
        raise ValueError("Vault key mismatch") from None
    _fernet = f


def lock() -> None:
    global _fernet
    _fernet = None


def is_unlocked() -> bool:
    return _fernet is not None


def encrypt(text: str) -> str:
    if not _fernet:
        raise RuntimeError("Vault is locked")
    return _fernet.encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    if not _fernet:
        raise RuntimeError("Vault is locked")
    return _fernet.decrypt(token.encode()).decode()


def rekey(old_pin: str, new_pin: str, rows) -> None:
    """Re-encrypt every saved password when the PIN changes. `rows` have a `.ciphertext` attribute."""
    global _fernet
    unlock(old_pin)
    plain = [(r, decrypt(r.ciphertext)) for r in rows]
    salt = os.urandom(16)
    f = _derive(new_pin, salt)
    new = [(r, f.encrypt(p.encode()).decode()) for r, p in plain]
    settings_store.set("vault_salt", base64.b64encode(salt).decode())
    settings_store.set("vault_check", f.encrypt(_CHECK).decode())
    for r, c in new:  # assign after the settings writes (avoids SQLite write-lock clash)
        r.ciphertext = c
    _fernet = f
