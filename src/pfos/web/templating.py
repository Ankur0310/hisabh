"""Jinja templates: only the PIN pages (setup and login). Every other screen is the React app at /app."""

from pathlib import Path

from fastapi.templating import Jinja2Templates

from pfos import config

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
templates.env.globals["APP_NAME"] = config.APP_NAME
templates.env.globals["BRAND"] = config.BRAND
templates.env.globals["REPO"] = config.REPO

STATIC = Path(__file__).resolve().parent / "static"


def asset(path: str) -> str:
    """URL of a static file with a version taken from its content, so a browser never keeps an old copy."""
    try:
        v = str((STATIC / path).stat().st_mtime_ns)
    except OSError:
        v = "0"
    return f"/static/{path}?v={v}"


templates.env.globals["asset"] = asset
