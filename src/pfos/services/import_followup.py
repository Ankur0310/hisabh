"""What runs after new statement rows are added, from the Import screen or from Gmail."""


def run() -> dict:
    """Link transfers, refresh investments and card payments, set aside failed payments, start the local AI.
    Returns {"linked", "failed", "tagging"}."""
    from pfos.db.session import session_scope
    from pfos.match import failed
    from pfos.services import investments as inv_svc
    from pfos.services import transfers as tr_svc
    from pfos.tagging import engine

    with session_scope() as s:
        linked = tr_svc.auto_link(s)["linked"]
        inv_svc.sync_us(s)
        inv_svc.sync_platform_money(s)
        inv_svc.sync_booked_gains(s)
        inv_svc.sync_us_value(s)
        tr_svc.sync_card_payments(s)
        failed_n = failed.auto_mark(s)
    _score()
    started = engine.pending_groups() > 0 and engine.start_background()
    return {"linked": linked, "failed": failed_n, "tagging": bool(started)}


def _score() -> None:
    """The plan's progress score moves with every import: keep this month's."""
    from datetime import date

    from pfos.db.session import session_scope
    from pfos.services import fplan_track

    try:
        with session_scope() as s:
            out = fplan_track.build(s)
        if not out.get("empty"):
            fplan_track.remember_score(out["score"]["score"], date.today())
    except Exception:  # noqa: BLE001 — the import is done; the score is worked out again when the plan opens
        pass
