"""First-run setup, login (PIN) and logout."""

import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos import config, security, settings_store
from pfos.services import onboarding, vault
from pfos.web.templating import templates

router = APIRouter()


def _login(request: Request):
    request.session["auth"] = True
    request.session["last_seen"] = time.time()


@router.get("/setup")
def setup_page(request: Request):
    if security.is_setup_done():
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "setup.html", {"error": None})


@router.post("/setup")
def setup_submit(request: Request, name: str = Form(...), pin: str = Form(...), confirm: str = Form(...)):
    if security.is_setup_done():
        return RedirectResponse("/login", status_code=303)
    name = name.strip()
    error = None if name else "Please enter your name."
    error = error or security.validate_new_pin(pin, confirm)
    if error:
        return templates.TemplateResponse(request, "setup.html", {"error": error, "name": name}, status_code=400)
    settings_store.set("owner_name", name)
    settings_store.set("pin_hash", security.hash_pin(pin))
    settings_store.set("owner_full_name", name)
    vault.unlock(pin)
    _login(request)

    onboarding.finish()
    if config.DEVICE == "phone":  # a phone starts by bringing your data from the laptop
        return RedirectResponse("/app/settings/phone?first=1", status_code=303)
    return RedirectResponse(_home(), status_code=303)


def _home() -> str:
    """Where the app opens: the React screens (frontend/ → web/spa)."""
    return "/app"


def _safe_next(path: str) -> str:
    """Only a page of this app (no other site) to go back to after the PIN."""
    return path if path.startswith("/") and not path.startswith("//") and "\\" not in path else "/"


@router.get("/login")
def login_page(request: Request, next: str = "/"):
    if not security.is_setup_done():
        return RedirectResponse("/setup", status_code=303)
    return _login_page(request, None, 200, next)


@router.post("/login")
def login_submit(request: Request, pin: str = Form(...), next: str = Form("/")):
    wait = security.lockout.seconds_left()
    if wait:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": f"Too many wrong PINs. Try again in {wait} seconds.", "wait": wait},
            status_code=429,
        )
    if security.verify_pin(pin, settings_store.get("pin_hash", "")):
        return _unlocked(request, pin, next)
    security.lockout.record_failure()
    return _login_page(request, "Wrong PIN.", 401, next)


def _login_page(request: Request, error: str | None, status: int, next: str = "/"):
    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": error, "wait": security.lockout.seconds_left(), "next": _safe_next(next), **_bio_flags()},
        status_code=status,
    )


def _bio_flags() -> dict:
    from pfos.services import biometric

    if config.DEVICE == "phone":
        return {"phone_finger": biometric.phone_state()["on"], "touch": False}
    return {"phone_finger": False, "touch": bool(biometric.touch_state()["keys"])}


def _unlocked(request: Request, pin: str, next: str):
    """The PIN is right (typed, or brought back by a fingerprint): open the vault and go in."""
    security.lockout.reset()
    try:
        vault.unlock(pin)
    except ValueError:
        return _login_page(
            request,
            "PIN accepted, but saved statement passwords can't be opened with it. Restore a backup or delete saved "
            "passwords in Settings.",
            409,
            next,
        )
    _login(request)
    from pfos.mail import auto as mail_auto

    mail_auto.kick()  # a Gmail check that waited for the PIN can run now
    target = _safe_next(next)
    return RedirectResponse(_home() if target == "/" else target, status_code=303)


@router.post("/login/fingerprint")
def login_fingerprint(request: Request, next: str = Form("/")):
    """Phone: Android asks for the touch; the PIN it keeps comes back and unlocks as if typed."""
    from pfos.services import biometric

    if security.lockout.seconds_left():
        return _login_page(request, "Too many wrong tries. Use your PIN in a moment.", 429, next)
    try:
        pin = biometric.phone_pin()
    except (biometric.NotOn, ValueError) as e:
        return _login_page(request, str(e), 401, next)
    if not security.verify_pin(pin, settings_store.get("pin_hash", "")):
        biometric.phone_off()  # it held an old PIN
        return _login_page(request, "The PIN changed since fingerprint unlock was turned on. Use your PIN.", 401, next)
    return _unlocked(request, pin, next)


@router.get("/login/touch/options")
def login_touch_options():
    from pfos.services import biometric

    return biometric.touch_options()


@router.post("/login/touch")
async def login_touch(request: Request):
    """Laptop: the browser asked for Touch ID and sends the passkey's secret; the PIN it unlocks opens the app."""
    from fastapi.responses import JSONResponse

    from pfos.services import biometric

    body = await request.json()
    if security.lockout.seconds_left():
        return JSONResponse({"error": "Too many wrong tries. Use your PIN in a moment."}, status_code=429)
    try:
        pin = biometric.touch_pin(str(body.get("id", "")), str(body.get("prf", "")))
    except (biometric.NotOn, ValueError) as e:
        security.lockout.record_failure()
        return JSONResponse({"error": str(e)}, status_code=401)
    if not security.verify_pin(pin, settings_store.get("pin_hash", "")):
        return JSONResponse({"error": "The PIN changed since Touch ID was turned on. Use your PIN."}, status_code=401)
    r = _unlocked(request, pin, str(body.get("next") or "/"))
    return JSONResponse({"go": r.headers.get("location", "/app")}, status_code=200 if r.status_code == 303 else 409)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    vault.lock()
    return RedirectResponse("/login", status_code=303)
