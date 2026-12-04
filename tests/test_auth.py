from pfos import security


def test_pin_hash_roundtrip():
    h = security.hash_pin("4321")
    assert security.verify_pin("4321", h)
    assert not security.verify_pin("1234", h)
    assert "4321" not in h


def test_first_run_redirects_to_setup(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/setup"


def test_setup_validates(client):
    r = client.post("/setup", data={"name": "A", "pin": "12", "confirm": "12"})
    assert r.status_code == 400 and "at least 4" in r.text
    r = client.post("/setup", data={"name": "A", "pin": "1234", "confirm": "9999"})
    assert r.status_code == 400 and "match" in r.text


def test_setup_then_the_app(logged_in):
    assert logged_in.get("/", follow_redirects=False).headers["location"] == "/app"
    assert logged_in.get("/api/v1/me").json()["name"] == "Asha Verma"


def test_setup_only_once(logged_in):
    r = logged_in.get("/setup", follow_redirects=False)
    assert r.headers["location"] == "/login"


def test_lock_and_login(logged_in):
    logged_in.post("/logout")
    assert logged_in.get("/", follow_redirects=False).headers["location"] == "/login"
    assert logged_in.post("/login", data={"pin": "0000"}).status_code == 401
    r = logged_in.post("/login", data={"pin": "4321"}, follow_redirects=False)
    assert r.status_code == 303
    assert logged_in.get("/").status_code == 200


def test_lockout_after_too_many_wrong_pins(logged_in):
    logged_in.post("/logout")
    for _ in range(5):
        logged_in.post("/login", data={"pin": "0000"})
    r = logged_in.post("/login", data={"pin": "4321"})
    assert r.status_code == 429


def test_idle_timeout(logged_in, monkeypatch):
    from pfos import config

    monkeypatch.setattr(config, "SESSION_IDLE_MINUTES", -1)
    assert logged_in.get("/", follow_redirects=False).headers["location"] == "/login"


def test_change_pin(logged_in):
    logged_in.post("/settings/pin", data={"current": "4321", "pin": "5678", "confirm": "5678"})
    logged_in.post("/logout")
    assert logged_in.post("/login", data={"pin": "4321"}).status_code == 401
    assert logged_in.post("/login", data={"pin": "5678"}, follow_redirects=False).status_code == 303


def test_placeholder_pages(logged_in):
    for path in ["/accounts", "/transactions", "/import", "/review", "/reports", "/settings"]:
        assert logged_in.get(path).status_code == 200


def test_pin_stored_hashed_not_plain(logged_in):
    from pfos import config

    assert b"4321" not in config.DB_PATH.read_bytes()
