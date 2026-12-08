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


@router.post("/disconnect")
def mail_disconnect():
    auto.disconnect()
    return auto.state()
