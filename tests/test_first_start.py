"""The app starts on a brand-new data folder: the database exists before anything reads a setting."""

from pfos import config
from pfos.db import session


def test_main_starts_on_an_empty_data_folder(tmp_path, monkeypatch):
    import uvicorn

    from pfos import main
    from pfos.services import phone_sync

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "finance.db")
    monkeypatch.setattr(config, "SECRET_PATH", tmp_path / ".session_secret")
    monkeypatch.setattr(phone_sync, "SERVE_ALLOWED", False)
    session.reset_engine()
    served = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.append(app))
    try:
        main.main()  # used to fail here: phone sync read its setting before the tables existed
    finally:
        session.reset_engine()
    assert len(served) == 1 and phone_sync.is_on() is False
