"""Statements from Gmail (laptop): connect with an app password, check now, undo one, disconnect."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pfos import config
from pfos.mail import auto

router = APIRouter(prefix="/api/v1/mail")


def _laptop() -> None:
    if config.DEVICE == "phone":
        raise HTTPException(400, "Gmail is read on the laptop; the phone gets the statements from there.")


@router.get("")
def mail_state():
    return auto.state()


class Connect(BaseModel):
    address: str
    password: str


@router.post("/connect")
def mail_connect(body: Connect):
    _laptop()
    try:
        auto.connect(body.address, body.password)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    auto.check_soon()
    return auto.state()


@router.post("/check")
def mail_check():
    _laptop()
    started = auto.check_soon()
    return {**auto.state(), "checking": True, "started": started}


@router.post("/undo/{batch_id}")
def mail_undo(batch_id: int):
    try:
        n = auto.undo(batch_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {**auto.state(), "removed": n}


class Disconnect(BaseModel):
    address: str | None = None  # None: every mailbox


@router.post("/disconnect")
def mail_disconnect(body: Disconnect | None = None):
    auto.disconnect(body.address if body else None)
    return auto.state()


class Unlock(BaseModel):
    token: str
    password: str


@router.post("/unlock")
def mail_unlock(body: Unlock):
    """The password for one waiting locked file: saved, then every waiting file is tried again."""
    _laptop()
    if not body.password.strip():
        raise HTTPException(400, "Enter the password.")
    try:
        r = auto.retry_locked(body.password.strip(), body.token)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {**auto.state(), **r}


class Details(BaseModel):
    name: str = ""
    dob: str = ""
    pan: str = ""
    mobile: str = ""


@router.post("/details")
def mail_details(body: Details):
    """Your details for locked statements (encrypted with your PIN); waiting files are tried at once."""
    from pfos.db.session import session_scope
    from pfos.services import pw_guess

    try:
        clean = pw_guess.clean(body.name, body.dob, body.pan, body.mobile)
        with session_scope() as s:
            pw_guess.save(s, clean)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    r = auto.retry_locked() if config.DEVICE != "phone" else {"opened": 0, "imported": 0}
    return {**auto.state(), **r}


@router.post("/details/forget")
def mail_details_forget():
    from pfos.db.session import session_scope
    from pfos.services import pw_guess

    with session_scope() as s:
        pw_guess.forget(s)
    return auto.state()


class Assign(BaseModel):
    token: str
    account: int | None = None  # None: not a statement, skip emails like this


@router.post("/assign")
def mail_assign(body: Assign):
    """Which account a waiting email is for (or skip it): remembered for emails like it."""
    _laptop()
    try:
        r = auto.assign(body.token, body.account)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return {**auto.state(), **r}


@router.post("/rules/forget")
def mail_rules_forget():
    auto.forget_rules()
    return auto.state()
