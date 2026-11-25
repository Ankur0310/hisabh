"""Small key/value store on top of the settings table."""

from pfos.db.models import Setting
from pfos.db.session import session_scope


def get(key: str, default: str | None = None) -> str | None:
    with session_scope() as s:
        row = s.get(Setting, key)
        return row.value if row else default


def set(key: str, value: str) -> None:  # noqa: A001 - simple API
    with session_scope() as s:
        row = s.get(Setting, key)
        if row:
            row.value = value
        else:
            s.add(Setting(key=key, value=value))
