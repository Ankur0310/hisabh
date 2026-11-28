from pathlib import Path

from fastapi.templating import Jinja2Templates

from pfos import config
from pfos.domain.money import format_inr

templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
templates.env.globals["APP_NAME"] = config.APP_NAME
templates.env.filters["inr"] = format_inr

NAV = [
    ("Overview", "/", True),
    ("Insights", "/insights", True),
    ("My plan", "/plan", True),
    ("Accounts", "/accounts", True),
    ("Transactions", "/transactions", True),
    ("Import", "/import", True),
    ("Review", "/review", True),
    ("Train AI", "/train", True),
    ("Waiting", "/ledger/waiting", True),
    ("People", "/people", True),
    ("Shares", "/people/shares", True),
    ("Lending", "/lending", True),
    ("Investments", "/investments", True),
    ("Budgets", "/budgets", True),
    ("Reports", "/reports", True),
    ("Goals", "/goals", True),
    ("Settings", "/settings", True),
]
templates.env.globals["NAV"] = NAV
