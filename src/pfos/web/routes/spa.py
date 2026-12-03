"""The new React screens (frontend/), built into web/spa and served at /app on the laptop and the phone."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse

router = APIRouter()

SPA = Path(__file__).resolve().parent.parent / "spa"

NOT_BUILT = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
<title>hisabh</title><body style="font-family: system-ui; padding: 32px; max-width: 560px">
<h1>The new screens are not built yet</h1>
<p>From the project folder run <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</code>,
then open this page again. The current screens still work at <a href="/">the home page</a>.</p>"""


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
