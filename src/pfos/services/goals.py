"""Basic goals (BR-O1–O3): saved = balances of linked accounts + manual amount. No returns/inflation (V2)."""

from datetime import date


def months_between(a: date, b: date) -> int:
    return max(0, (b.year - a.year) * 12 + (b.month - a.month))


def progress(goal, balances: dict, today: date = None) -> dict:
    today = today or date.today()
    ids = [int(x) for x in (goal.account_ids or "").split(",") if x.strip().isdigit()]
    saved = sum(balances.get(i, 0) for i in ids) + (goal.manual_paise or 0)
    remaining = max(0, goal.target_paise - saved)
    months = months_between(today, goal.target_date) if goal.target_date else None
    monthly = (remaining // months) if months else (remaining if months == 0 else None)
    return dict(
        saved=saved,
        remaining=remaining,
        pct=min(1.0, saved / goal.target_paise) if goal.target_paise else 0,
        months=months,
        monthly=monthly,
        account_ids=ids,
        formula="(target − saved) ÷ months left" if months else "",
    )
