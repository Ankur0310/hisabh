"""Bank SMS on the phone: turn it on, ask Android for permission, read new messages (the app does it on open)."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from pfos.db.session import session_scope
from pfos.sms import android, capture

router = APIRouter(prefix="/api/v1/sms")
_reading = threading.Lock()  # the app may ask twice at once (open + coming back): read once


def _state() -> dict[str, Any]:
    with session_scope() as s:
        st = capture.state(s)
    return {**st, "available": android.available(), "permission": android.has_permission()}


@router.get("")
def sms_state():
    return _state()


class Switch(BaseModel):
    on: bool


@router.post("/on")
def sms_switch(body: Switch):
    with session_scope() as s:
        capture._put(s, capture.ON, "1" if body.on else "0")
    if body.on and android.available() and not android.has_permission():
        android.ask()  # Android shows its own question; the app checks again when you come back
    return _state()


@router.post("/ask")
def sms_ask():
    android.ask()
    return {"ok": True}


@router.post("/open-settings")
def sms_open_settings():
    android.open_settings()
    return {"ok": True}


@router.post("/read")
def sms_read():
    """Read the SMS that came since the last read and add the bank payments in them."""
    st = _state()
    if not (st["on"] and st["available"] and st["permission"]):
        return {"added": 0, "read": 0, **st}
    with _reading:
        # always the last 45 days: an SMS skipped before (its account's digits weren't filled in yet) is read
        # again once they are; SMS already added are recognised and not added twice
        try:
            messages = android.read(android.since(0))
        except Exception as e:  # noqa: BLE001 - say what failed, on the card
            return {
                **st,
                "added": 0,
                "read": 0,
                "error": f"Reading SMS on the phone: {type(e).__name__}: {str(e)[:160]}",
            }
        try:
            with session_scope() as s:
                res = capture.take(s, messages)
        except Exception as e:  # noqa: BLE001
            return {**st, "added": 0, "read": len(messages), "error": f"Saving: {type(e).__name__}: {str(e)[:160]}"}
        if res.added:
            from pfos.services import ledger_sync

            with session_scope() as s:  # the new lines show on Today and Money at once
                ledger_sync.ensure_fresh(s)
    counts = {"notPayment": res.not_payment, "onStatement": res.on_statement, "seen": res.seen,
              "unreadable": res.unreadable, "error": res.error,
              "skipped": sorted(res.skipped, key=lambda x: -x["at"])}  # fmt: skip
    return {**_state(), "added": res.added, "read": len(messages), "missingAccount": res.no_account, **counts}
