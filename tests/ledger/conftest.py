import pytest


@pytest.fixture
def db(tmp_path, monkeypatch):
    """A fresh, fully migrated database (V0 tables + ledger tables)."""
    from pfos import config
    from pfos.db import session
    from pfos.db.migrate import upgrade_to_latest

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "finance.db")
    session.reset_engine()
    upgrade_to_latest()
    yield session
    session.reset_engine()
