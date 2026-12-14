"""Personal Finance OS — app entry point. Runs on localhost only."""

import logging
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from pfos import config, security
from pfos.db.migrate import upgrade_to_latest
from pfos.services import vault
from pfos.web.routes import (
    accounts,
    ai_setup,
    api,
    api_bio,
    api_edit,
    api_fplan,
    api_inbox,
    api_mail,
    api_pages,
    api_sms,
    auth,
    categories,
    feedback,
    imports,
    inbox,
    ledger,
    loans,
    pages,
    people,
    phone,
    planning,
    review,
    spa,
    train,
    transactions,
)

PUBLIC_PATHS = ("/setup", "/login", "/static", "/app/assets")


class AuthMiddleware(BaseHTTPMiddleware):
    """Every page needs a PIN login; sessions auto-lock after inactivity."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith(PUBLIC_PATHS):
            if not security.is_setup_done():
                return RedirectResponse("/setup", status_code=303)
            sess = request.session
            idle = time.time() - sess.get("last_seen", 0)
            if not sess.get("auth") or idle > config.SESSION_IDLE_MINUTES * 60 or not vault.is_unlocked():
                sess.clear()
                vault.lock()
                if path.startswith("/api/"):  # the React screens show their own lock
                    return JSONResponse({"detail": "locked"}, status_code=401)
                return RedirectResponse("/login" if path == "/" else "/login?next=" + quote(path), status_code=303)
            sess["last_seen"] = time.time()
            if request.method == "GET" and not path.endswith(QUIET_PATHS):
                await run_in_threadpool(_ledger_fresh)
        return await call_next(request)


QUIET_PATHS = ("/status",)  # progress polled every second: never worth a rebuild


_checked: dict[str, int] = {}  # data generation at which the ledger was last found up to date


def _ledger_fresh() -> None:
    """Before a page is shown, bring the ledger up to date with the statement rows (see ledger_sync).
    Not while the local AI is sorting: it changes rows every few seconds, and a rebuild for each change
    would keep the database busy under it. The page that opens when it finishes rebuilds once. The first build is
    never held back: right after a first import the job is running, and Today would stay empty until it ends."""
    from pfos.db.session import session_scope
    from pfos.services import ledger_sync
    from pfos.tagging import engine

    if engine.STATUS.get("state") == "running":
        with session_scope() as s:
            if ledger_sync.has_ledger(s):
                return
    from pfos import config
    from pfos.db.session import generation

    here = str(config.DB_PATH)
    if _checked.get(here) == generation():  # nothing changed since the last check
        return
    try:
        with session_scope() as s:
            ledger_sync.ensure_fresh(s)
        _checked[here] = generation()
    except Exception:  # never block a page; the old ledger stays as it was (the transaction rolled back)
        logging.getLogger(__name__).exception("Could not bring the ledger up to date")


class LocalOnlyMiddleware(BaseHTTPMiddleware):
    """Refuse any request that does not come from this computer."""

    async def dispatch(self, request: Request, call_next):
        client = request.client.host if request.client else ""
        if client not in ("127.0.0.1", "::1", "testclient"):
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse("Forbidden: local access only", status_code=403)
        return await call_next(request)


def _backfill():
    from pfos import settings_store
    from pfos.db.session import session_scope
    from pfos.tagging import learned

    try:
        with session_scope() as s:
            res = learned.backfill(s)
            fixes = learned.maintenance(s)
            learned.apply_small_spends(s)  # D74: every start, idempotent
            from pfos.services.transfers import fix_card_bill_repayments, sync_card_payments

            fix_card_bill_repayments(s)  # D81: every start, idempotent
            sync_card_payments(s)  # D63: every start, idempotent
            from pfos.services.investments import fix_us_handle, sync_platform_money, sync_us

            if not settings_store.get("fix_us_handle_v2"):
                fixes["fix_us_handle_v2"] = fix_us_handle(s)
                settings_us = True
            else:
                settings_us = False
            sync_platform_money(s)  # D64
            from pfos.services.investments import sync_booked_gains, sync_us_value

            sync_booked_gains(s)  # D68
            if not settings_store.get("fix_restore_replaced_history"):
                from pfos.services.imports import restore_replaced_history

                fixes["fix_restore_replaced_history"] = restore_replaced_history(s)
        if res.get("set_flag"):
            settings_store.set("rules_backfilled", "1")  # written after the backfill commits (no write-lock clash)
        for k in fixes:
            settings_store.set(k, "1")
        if settings_us:
            settings_store.set("us_funding_handle", "finzoome")
            with session_scope() as s:
                sync_us(s)  # D67: US funding = payments to Finzoomers
        with session_scope() as s:
            sync_us_value(s)  # D68: after any US mirrors
    except Exception as e:  # noqa: BLE001 — never block startup
        print(f"Backfill skipped: {e}")


def create_app() -> FastAPI:
    upgrade_to_latest()
    _backfill()
    app = FastAPI(title=config.APP_NAME, docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).resolve().parent / "web" / "static")), name="static")
    app.include_router(auth.router)
    app.include_router(pages.router)
    app.include_router(accounts.router)
    app.include_router(transactions.router)
    app.include_router(categories.router)
    app.include_router(imports.router)
    app.include_router(review.router)
    app.include_router(planning.router)
    app.include_router(train.router)
    app.include_router(ledger.router)
    app.include_router(people.router)
    app.include_router(inbox.router)
    app.include_router(feedback.router)
    app.include_router(loans.router)
    app.include_router(ai_setup.router)
    app.include_router(phone.router)
    app.include_router(api.router)
    app.include_router(api_inbox.router)
    app.include_router(api_edit.router)
    app.include_router(api_sms.router)
    app.include_router(api_mail.router)
    app.include_router(api_fplan.router)
    app.include_router(api_bio.router)
    app.include_router(api_pages.router)
    app.include_router(spa.router)
    # Order: last added runs first → LocalOnly, Session, Auth
    app.add_middleware(AuthMiddleware)
    app.add_middleware(
        SessionMiddleware,
        secret_key=security.session_secret(),
        session_cookie=f"pfos_session_{config.PORT}",  # one cookie per port: two copies can run side by side
        same_site="strict",
        https_only=False,
        max_age=None,
    )
    app.add_middleware(LocalOnlyMiddleware)
    return app


def main():
    import uvicorn

    assert config.HOST == "127.0.0.1", "Refusing to run on anything but localhost"
    from pfos.services import phone_sync

    app = create_app()  # first: it creates or upgrades the database that phone sync reads its setting from
    phone_sync.SERVE_ALLOWED = True  # only the real app opens the phone listener, and only if you turned it on
    if phone_sync.start() == "running":
        print(f"Phone sync is on: paired phones on this Wi-Fi can fetch their locked copy (port {phone_sync.port()}).")
    from pfos.mail import auto as mail_auto

    mail_auto.start()  # statements from Gmail, if you connected it: checks while the app is unlocked
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")


if __name__ == "__main__":
    main()
