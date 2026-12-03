"""Settings > Phone: turn phone sync on or off, pair a phone with a QR code, forget a phone."""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos import settings_store
from pfos.services import phone_sync
from pfos.web.templating import templates

router = APIRouter()


def _back(msg: str) -> RedirectResponse:
    return RedirectResponse("/settings/phone?msg=" + quote(msg), status_code=303)


def _common() -> dict:
    """What both versions of the page show: this device's kind, its laptop (on a phone), recent syncs."""
    from pfos import config
    from pfos.db.session import session_scope
    from pfos.sync import client, engine

    try:
        with session_scope() as s:
            recent = engine.recent(s, 5)
    except Exception:  # an old database without the sync tables yet
        recent = []
    from pfos.services import app_update

    version = app_update.current() if config.DEVICE == "phone" else None
    return {"device": config.DEVICE, "peer": client.peer(), "recent": recent, "version": version}


@router.get("/settings/phone")
def phone_page(request: Request, msg: str = "", err: str = "", update: str = "", first: int = 0):
    return templates.TemplateResponse(
        request,
        "phone.html",
        {
            **_common(),
            "active": "/settings/phone",
            "msg": msg,
            "err": err,
            "update": update,
            "first": first,
            "on": phone_sync.is_on(),
            "running": phone_sync.running(),
            "allowed": phone_sync.SERVE_ALLOWED,
            "port": phone_sync.port(),
            "hosts": phone_sync.lan_addresses(),
            "devices": phone_sync.devices(),
            "qr": None,
        },
    )


@router.post("/settings/phone/switch")
def phone_switch(on: str = Form("")):
    if on == "1":
        settings_store.set("phone_sync_on", "1")
        state = phone_sync.start()
        if state == "busy":
            return _back(f"Phone sync is on, but port {phone_sync.port()} is in use by another program.")
        return _back("Phone sync is on. Pair your phone below, on the same Wi-Fi.")
    settings_store.set("phone_sync_on", "0")
    phone_sync.stop()
    return _back("Phone sync is off. Your phone keeps its last copy until it syncs again.")


@router.post("/settings/phone/pair")
def phone_pair(request: Request, name: str = Form("My phone")):
    if not phone_sync.is_on():
        return _back("Turn phone sync on first.")
    phone_sync.start()
    qr = phone_sync.pair(name)
    import json

    return templates.TemplateResponse(
        request,
        "phone.html",
        {
            "active": "/settings/phone",
            "msg": "",
            "on": True,
            "running": phone_sync.running(),
            "allowed": phone_sync.SERVE_ALLOWED,
            "port": phone_sync.port(),
            "hosts": qr["hosts"],
            "devices": phone_sync.devices(),
            **_common(),
            "qr": json.dumps(qr, separators=(",", ":")),
            "qr_name": name,
        },
    )


@router.post("/settings/phone/{dev_id}/forget")
def phone_forget(dev_id: str):
    phone_sync.forget(dev_id)
    return _back("That phone can't sync any more. Its copy stays on it until you clear the app there.")


# ---------------------------------------------------------------- on the phone: pair with a laptop and sync


@router.post("/settings/phone/peer")
def phone_peer(text: str = Form("")):
    from pfos.sync import client

    try:
        client.pair(text)
    except client.SyncError as e:
        return RedirectResponse("/settings/phone?err=" + quote(str(e)), status_code=303)
    return sync_now()


@router.post("/settings/phone/peer/forget")
def phone_peer_forget():
    from pfos.sync import client

    client.forget()
    return _back("This device is no longer paired with a laptop. Your data here stays.")


@router.post("/settings/phone/sync-now")
def sync_now():
    from pfos.sync import client

    try:
        done = client.sync_now()
    except client.SyncError as e:
        return RedirectResponse("/settings/phone?err=" + quote(str(e)), status_code=303)
    n, over = done["changed"], len(done["report"])
    msg = f"Synced with the laptop: {n} change{'s' if n != 1 else ''} came in."
    if over:
        msg += (
            f" {over} item{'s were' if over != 1 else ' was'} changed on both; the newer change was kept (see below)."
        )
    return _back(msg)


# ---------------------------------------------------------------- on the phone: update the app from inside it


@router.post("/settings/phone/update/check")
def update_check():
    from pfos.services import app_update

    try:
        r = app_update.check()
    except app_update.UpdateError as e:
        return RedirectResponse("/settings/phone?err=" + quote(str(e)), status_code=303)
    if not r["newer"]:
        return _back(f"You have the newest version ({r['current']['name']}).")
    return RedirectResponse(f"/settings/phone?update={quote(str(r['latest'].get('name', '')))}#update", status_code=303)


@router.post("/settings/phone/update/install")
def update_install():
    from pfos.services import app_update

    try:
        msg = app_update.install()
    except app_update.UpdateError as e:
        return RedirectResponse("/settings/phone?err=" + quote(str(e)) + "#update", status_code=303)
    return _back(msg)
