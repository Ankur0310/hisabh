"""Open statement files of any supported type; detect and remove passwords (in memory)."""

import io
from dataclasses import dataclass

import pikepdf

PDF, XLSX, XLS, CSV, HTML, UNKNOWN = "pdf", "xlsx", "xls", "csv", "html", "unknown"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class PasswordRequired(Exception):
    pass


class WrongPassword(Exception):
    pass


@dataclass
class OpenedFile:
    kind: str
    data: bytes  # decrypted bytes
    was_encrypted: bool


def sniff(name: str, data: bytes) -> str:
    n = name.lower()
    if data[:4] == b"%PDF":
        return PDF
    if data[:2] == b"PK":
        return XLSX
    if data[:8] == OLE_MAGIC:
        return XLS  # old Excel, or an encrypted xlsx (also OLE)
    head = data[:600].lstrip().lower()
    if head.startswith((b"<html", b"<!doctype", b"<table", b"<?xml")) or b"<table" in head:
        return HTML
    if n.endswith((".csv", ".txt")) or b"," in data[:2000]:
        return CSV
    return UNKNOWN


def _pdf(data: bytes, password):
    try:
        with pikepdf.open(io.BytesIO(data)) as pdf:
            encrypted = pdf.is_encrypted
            if not encrypted:
                return OpenedFile(PDF, data, False)
            out = io.BytesIO()
            pdf.save(out, encryption=False)  # owner-password-only PDFs: remove restrictions
            return OpenedFile(PDF, out.getvalue(), True)
    except pikepdf.PasswordError:
        pass
    if password is None:
        raise PasswordRequired()
    try:
        with pikepdf.open(io.BytesIO(data), password=password) as pdf:
            out = io.BytesIO()
            pdf.save(out, encryption=False)
            return OpenedFile(PDF, out.getvalue(), True)
    except pikepdf.PasswordError:
        raise WrongPassword() from None


def _office(data: bytes, password):
    import msoffcrypto

    try:
        office = msoffcrypto.OfficeFile(io.BytesIO(data))
        encrypted = office.is_encrypted()
    except Exception:
        return OpenedFile(XLS, data, False)  # plain old .xls
    if not encrypted:
        return OpenedFile(XLS, data, False)
    if password is None:
        raise PasswordRequired()
    out = io.BytesIO()
    try:
        office.load_key(password=password)
        office.decrypt(out)
    except Exception:
        raise WrongPassword() from None
    dec = out.getvalue()
    return OpenedFile(XLSX if dec[:2] == b"PK" else XLS, dec, True)


def open_file(name: str, data: bytes, password=None) -> OpenedFile:
    """Return decrypted content. Raises PasswordRequired / WrongPassword when relevant."""
    kind = sniff(name, data)
    if kind == PDF:
        return _pdf(data, password)
    if kind == XLS:
        return _office(data, password)
    return OpenedFile(kind, data, False)
