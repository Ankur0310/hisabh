"""First-run setup, login (PIN) and logout."""

import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from pfos import security, settings_store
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
    from pfos import config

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
    return templates.TemplateResponse(
        request, "login.html", {"error": None, "wait": security.lockout.seconds_left(), "next": _safe_next(next)}
    )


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
        security.lockout.reset()
        try:
            vault.unlock(pin)
        except ValueError:
            return templates.TemplateResponse(
                request,
                "login.html",
                {
                    "error": "PIN accepted, but saved statement passwords can't be opened with it. Restore a backup or "
                    "delete saved passwords in Settings.",
                    "wait": 0,
                },
                status_code=409,
            )
        _login(request)
        from pfos.mail import auto as mail_auto

        mail_auto.kick()  # a Gmail check that waited for the PIN can run now
        target = _safe_next(next)
        return RedirectResponse(_home() if target == "/" else target, status_code=303)
    security.lockout.record_failure()
    return templates.TemplateResponse(
        request, "login.html", {"error": "Wrong PIN.", "wait": security.lockout.seconds_left()}, status_code=401
    )


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    vault.lock()
    return RedirectResponse("/login", status_code=303)
