"""Database engine and session. One SQLite file in data/."""

import threading
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from pfos import config

_engine = None
_SessionLocal = None

# How many times this database has changed since the app started: work built from the data (the Inbox's
# questions) is kept until this moves. Any committed session that added, changed or deleted a row moves it.
_generation = 0
_gen_lock = threading.Lock()


def generation() -> int:
    return _generation


def per_generation(fn):
    """Keep a read-only calculation's result until the data changes (generation moves). Not used, and not
    kept, inside a session that has changed something not yet committed: it would see data others don't."""
    import copy
    import functools

    kept: dict = {}

    @functools.wraps(fn)
    def wrapper(s, *args, **kwargs):
        if s.new or s.dirty or s.deleted or s.info.get("wrote"):
            return fn(s, *args, **kwargs)
        key = (str(config.DB_PATH), _generation, args, tuple(sorted(kwargs.items())))
        if key not in kept:
            if len(kept) > 64:
                kept.clear()
            kept[key] = fn(s, *args, **kwargs)
        return copy.copy(kept[key])  # the caller may sort or change its copy

    return wrapper


@event.listens_for(Session, "after_flush")
def _note_write(session, _ctx):
    if session.new or session.dirty or session.deleted:
        session.info["wrote"] = True


@event.listens_for(Session, "do_orm_execute")
def _note_statement(state):
    if state.is_insert or state.is_update or state.is_delete:  # s.execute(delete(...)) and friends
        state.session.info["wrote"] = True


@event.listens_for(Session, "after_commit")
def _bump(session):
    global _generation
    if session.info.pop("wrote", False):
        with _gen_lock:
            _generation += 1


@event.listens_for(Session, "after_rollback")
def _forget_write(session):
    session.info.pop("wrote", None)


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        # timeout: how long a write waits for another one to finish before giving up ("database is locked")
        _engine = create_engine(f"sqlite:///{config.DB_PATH}", future=True, connect_args={"timeout": 30})

        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(conn, _record):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def reset_engine():
    """Used by tests to point at a fresh database."""
    global _engine, _SessionLocal
    global _generation
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
    _generation += 1


@contextmanager
def session_scope():
    get_engine()
    s = _SessionLocal()
    try:
        yield s
        s.commit()
        for done in s.info.pop("on_commit", []):  # work to keep, now that this session's changes are in
            done()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


from pfos.sync.engine import stamp_writes  # noqa: E402 - after the session events above

event.listen(Session, "after_flush", stamp_writes)  # rows you add or change get a uid and a "changed at" time
