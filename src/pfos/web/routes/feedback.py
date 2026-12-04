"""Feedback: the app sends nothing itself. It writes the message out, shows it, and hands it to the
browser as a new GitHub issue (or an email), where the person reads it again before sending."""

import platform
import sys
from importlib import metadata

from fastapi import APIRouter, Request

router = APIRouter()
KINDS = {
    "broke": "Something broke",
    "confusing": "Something was confusing",
    "idea": "An idea",
    "liked": "Something I liked",
}
MAX_URL_BODY = 6000  # GitHub's new-issue link stops working past about 8 KB


def system_line() -> str:
    try:
        version = metadata.version("pfos")
    except metadata.PackageNotFoundError:
        version = "dev"
    os_name = {"Darwin": "macOS " + platform.mac_ver()[0]}.get(
        platform.system(), platform.system() + " " + platform.release()
    )
    return f"hisabh {version} · {os_name.strip()} · Python {sys.version.split()[0]}"


def compose(kind: str, message: str, page: str, include_system: bool) -> tuple[str, str]:
    label = KINDS.get(kind, KINDS["idea"])
    first = message.strip().splitlines()[0] if message.strip() else label
    title = f"{label}: {first[:70]}"
    body = message.strip() or "(no message)"
    extra = []
    if page:
        extra.append(f"Page: {page}")
    if include_system:
        extra.append(system_line())
    if extra:
        body += "\n\n---\n" + "\n".join(extra)
    return title, body[:MAX_URL_BODY]


def _from(request: Request) -> str:
    ref = request.headers.get("referer", "")
    host = f"http://{request.url.netloc}"
    path = ref[len(host) :] if ref.startswith(host) else ""
    return "" if path.startswith("/feedback") else path.split("?")[0]
