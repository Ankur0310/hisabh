"""The new React screens (frontend/), built into web/spa and served at /app on the laptop and the phone."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

router = APIRouter()

SPA = Path(__file__).resolve().parent.parent / "spa"

NOT_BUILT = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
<title>hisabh</title><body style="font-family: system-ui; padding: 32px; max-width: 560px">
<h1>The new screens are not built yet</h1>
<p>From the project folder run <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>,
then open this page again.</p>"""


@router.get("/app", include_in_schema=False)
@router.get("/app/{path:path}", include_in_schema=False)
def app_shell(path: str = ""):
    """A built file if one matches (scripts, fonts); otherwise the app's page, which routes on its own."""
    if path:
        f = (SPA / path).resolve()
        if f.is_file() and SPA in f.parents:
            return FileResponse(f)
    index = SPA / "index.html"
    if not index.is_file():
        return HTMLResponse(NOT_BUILT)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


# The old pages' addresses, now screens of the app. The save handlers still answer with a redirect to one of these
# (with ?msg= or ?error=), and the app reads that message from where it lands, so each keeps its query string.
LEGACY = {
    "/": "/app",
    "/more": "/app",
    "/welcome": "/app",
    "/inbox": "/app/inbox",
    "/ai": "/app/inbox",
    "/review": "/app/inbox",
    "/train": "/app/inbox",
    "/ledger/waiting": "/app/inbox",
    "/money": "/app/money",
    "/transactions": "/app/money/transactions",
    "/transactions/new": "/app/money",
    "/accounts": "/app/money/accounts",
    "/loans/new": "/app/money",
    "/transfers": "/app/money/transfers",
    "/people": "/app/people",
    "/people/shares": "/app/people",
    "/lending": "/app/people",
    "/investments": "/app/investments",
    "/plan": "/app/plan",
    "/budgets": "/app/plan",
    "/goals": "/app/plan",
    "/reports": "/app/reports",
    "/insights": "/app/reports",
    "/import": "/app/import",
    "/settings": "/app/settings",
    "/settings/rules": "/app/settings/rules",
    "/settings/categories": "/app/settings/categories",
    "/settings/phone": "/app/settings/phone",
    "/feedback": "/app/feedback",
}
# Old addresses under a prefix (an account's page, an import batch, the welcome steps).
LEGACY_PREFIX = (
    ("/accounts/", "/app/money/accounts"),
    ("/transactions/", "/app/money/transactions"),
    ("/import/", "/app/import"),
    ("/welcome", "/app"),
)


def legacy_target(path: str) -> str | None:
    if path in LEGACY:
        return LEGACY[path]
    return next((to for pre, to in LEGACY_PREFIX if path.startswith(pre)), None)


def _legacy(request: Request):
    to = legacy_target(request.url.path) or "/app"
    q = request.url.query
    return RedirectResponse(to + ("?" + q if q else ""), status_code=303)


for _path in LEGACY:
    router.add_api_route(_path, _legacy, methods=["GET"], include_in_schema=False)
for _pre, _ in LEGACY_PREFIX:
    router.add_api_route(_pre.rstrip("/") + "/{rest:path}", _legacy, methods=["GET"], include_in_schema=False)
