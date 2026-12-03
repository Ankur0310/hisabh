from pfos import config


def test_host_is_localhost():
    assert config.HOST == "127.0.0.1"


def test_remote_client_rejected():
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    from pfos.main import LocalOnlyMiddleware

    app = FastAPI()

    @app.get("/x")
    def x():
        return {"ok": True}

    app.add_middleware(LocalOnlyMiddleware)
    import inspect

    import pytest

    if "client" not in inspect.signature(TestClient.__init__).parameters:  # the phone's older Starlette
        pytest.skip("this Starlette's test client can't pretend to be another computer")
    remote = TestClient(app, client=("192.168.1.20", 5000))
    assert remote.get("/x").status_code == 403
    local = TestClient(app, client=("127.0.0.1", 5000))
    assert local.get("/x").status_code == 200


def test_no_api_docs_exposed(client):
    assert client.get("/docs", follow_redirects=False).status_code in (303, 404)
    assert client.get("/openapi.json", follow_redirects=False).status_code in (303, 404)


def test_no_api_docs_even_when_logged_in(logged_in):
    assert logged_in.get("/docs").status_code == 404
    assert logged_in.get("/openapi.json").status_code == 404
