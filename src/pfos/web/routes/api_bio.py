"""Fingerprint unlock settings (D91): turn it on (with the PIN once) or off, on the phone or this computer."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pfos import config
from pfos.services import biometric

router = APIRouter(prefix="/api/v1/bio")


def _state() -> dict:
    return {
        "device": config.DEVICE,
        "phone": biometric.phone_state() if config.DEVICE == "phone" else None,
        "touch": biometric.touch_state() if config.DEVICE != "phone" else None,
    }


@router.get("")
def bio_state():
    return _state()


class Pin(BaseModel):
    pin: str


@router.post("/phone/on")
def bio_phone_on(body: Pin):
    try:
        biometric.phone_on(body.pin)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _state()


@router.post("/phone/off")
def bio_phone_off():
    biometric.phone_off()
    return _state()


@router.post("/touch/begin")
def bio_touch_begin():
    return biometric.touch_begin()


class Finish(BaseModel):
    challenge: str
    id: str
    prf: str
    pin: str
    name: str = ""


@router.post("/touch/finish")
def bio_touch_finish(body: Finish):
    try:
        biometric.touch_finish(body.challenge, body.id, body.prf, body.pin, body.name)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return _state()


class Forget(BaseModel):
    id: str | None = None


@router.post("/touch/forget")
def bio_touch_forget(body: Forget):
    biometric.touch_forget(body.id)
    return _state()
