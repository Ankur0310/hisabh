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


@router.get("/settings/phone")
def phone_page(request: Request, msg: str = ""):
    return templates.TemplateResponse(
        request,
        "phone.html",
        {
            "active": "/settings/phone",
            "msg": msg,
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
            "qr": json.dumps(qr, separators=(",", ":")),
            "qr_name": name,
        },
    )


@router.post("/settings/phone/{dev_id}/forget")
def phone_forget(dev_id: str):
    phone_sync.forget(dev_id)
    return _back("That phone can't sync any more. Its copy stays on it until you clear the app there.")
