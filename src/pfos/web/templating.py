from pathlib import Path

from fastapi.templating import Jinja2Templates

from pfos import config
from pfos.domain.money import format_inr

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
templates.env.globals["APP_NAME"] = config.APP_NAME
templates.env.filters["inr"] = format_inr

templates.env.filters["inr0"] = lambda paise: format_inr(
    (abs(paise) + 50) // 100 * 100 * (1 if paise >= 0 else -1), decimals=False
)
templates.env.globals["BRAND"] = config.BRAND


def _money(minor: int, currency: str = "INR") -> str:
    """An amount in its own currency: rupees with Indian grouping, others like C$1,234.56."""
    from pfos.ledger.fx import fmt

    if not currency or currency == "INR":
        return templates.env.filters["inr0"](minor)
    return fmt(minor, currency)


templates.env.filters["money"] = _money
templates.env.globals["BRAND"] = config.BRAND

STATIC = Path(__file__).resolve().parent / "static"


def asset(path: str) -> str:
    """URL of a static file with a version taken from its content, so a browser never keeps an old copy."""
    try:
        v = str((STATIC / path).stat().st_mtime_ns)
    except OSError:
        v = "0"
    return f"/static/{path}?v={v}"


templates.env.globals["asset"] = asset

# The seven views. Each owns the older pages that now live inside it (shown as tabs under the title).
# (label, path, paths that belong to it)
NAV: list[tuple[str, str, tuple[str, ...]]] = [
    ("Today", "/", ("/",)),
    ("Inbox", "/inbox", ("/inbox", "/review", "/train", "/ledger/waiting", "/people/shares", "/ai")),
    ("Money", "/money", ("/money", "/accounts", "/transactions", "/transfers")),
    ("People", "/people", ("/people", "/lending")),
    ("Investments", "/investments", ("/investments",)),
    ("Plan", "/plan", ("/plan", "/budgets", "/goals")),
    ("Reports", "/reports", ("/reports", "/insights")),
]
FOOT: list[tuple[str, str, tuple[str, ...]]] = [
    ("Import statements", "/import", ("/import",)),
    ("Settings", "/settings", ("/settings",)),
    ("Feedback", "/feedback", ("/feedback",)),
]
TABS: dict[str, list[tuple[str, str]]] = {
    "/inbox": [("Questions", "/inbox"), ("Local AI", "/ai")],
    "/money": [
        ("Overview", "/money"),
        ("All transactions", "/transactions"),
        ("Accounts", "/accounts"),
        ("Transfers", "/transfers"),
    ],
    "/people": [("People", "/people")],
    "/plan": [("My plan", "/plan"), ("Budgets", "/budgets"), ("Goals", "/goals")],
    "/reports": [("Reports", "/reports"), ("Money story", "/insights")],
    "/settings": [
        ("Settings", "/settings"),
        ("Rules", "/settings/rules"),
        ("Categories", "/settings/categories"),
        ("Phone", "/settings/phone"),
    ],
}


def section_of(active: str | None) -> str:
    """Which menu item a page belongs to: the longest matching path wins."""
    if not active:
        return ""
    best, best_len = "", -1
    for _, path, owned in NAV + FOOT:
        for o in owned:
            hit = active == o if o == "/" else active == o or active.startswith(o + "/")
            if hit and len(o) > best_len:
                best, best_len = path, len(o)
    return best


from pfos.web.icons import category_icon  # noqa: E402

templates.env.filters["icon"] = category_icon
templates.env.globals["DEVICE"] = config.DEVICE
templates.env.globals["NAV"] = NAV
templates.env.globals["REPO"] = config.REPO
templates.env.globals["FOOT"] = FOOT
templates.env.globals["TABS"] = TABS
templates.env.globals["section_of"] = section_of


def _inbox_badge() -> int:
    from pfos.views import inbox

    return inbox.badge()


templates.env.globals["inbox_badge"] = _inbox_badge
