"""Read-only access to a Gmail mailbox over IMAP, signed in with an app password.

Only searches and downloads messages: nothing is sent, moved, marked read or deleted (the folder is opened with
EXAMINE, which is read-only).
"""

from __future__ import annotations

import imaplib
import re
import ssl
from datetime import date

HOST = "imap.gmail.com"
PORT = 993
TIMEOUT = 60  # seconds with no data at all before giving up (a slow download still goes on)
MAX_MESSAGE = 25 * 1024 * 1024  # Gmail's own attachment limit

# Emails that may carry a statement: any attachment we can read, with a statement-like word somewhere. The
# reader still checks every file, so this only keeps the download small.
WORDS = ("statement", "estatement", "bill", "holdings", "report")
# trading and exchange emails (locked PDFs that aren't statements hisabh reads): not even downloaded
SKIP_SUBJECTS = (
    "contract note",
    "margin statement",
    "retention statement",
    "securities balance",
    "trades executed",
    "holding cum transaction",
    "mtf position",
    "receipt",
)
SKIP_FROM = ("nse.co.in", "bseindia.in", "cdslindia.co.in", "stripe.com")
FILES = ("pdf", "csv", "xls", "xlsx")


class LoginFailed(Exception):
    """Gmail refused the address or app password."""


class CantReach(Exception):
    """No connection to Gmail (offline, blocked, or Gmail is down)."""


def gmail_query(since: date) -> str:
    files = " OR ".join(f"filename:{x}" for x in FILES)
    words = " OR ".join(WORDS)
    skip = " ".join(f"-subject:({x})" for x in SKIP_SUBJECTS) + " " + " ".join(f"-from:{d}" for d in SKIP_FROM)
    return f"has:attachment ({files}) ({words}) {skip} after:{since:%Y/%m/%d}"


class GmailImap:
    """One signed-in, read-only connection."""

    def __init__(self, address: str, password: str):
        try:
            self.imap = imaplib.IMAP4_SSL(HOST, PORT, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
        except (TimeoutError, OSError, ssl.SSLError) as e:
            raise CantReach(f"Couldn't reach Gmail ({e}).") from None
        try:
            self.imap.login(address, password)
        except imaplib.IMAP4.error as e:
            self.close()
            raise LoginFailed(str(e)) from None
        self.imap.select(self._all_mail(), readonly=True)

    def _all_mail(self) -> str:
        """Gmail's “All Mail” folder (its name depends on your Gmail language), so labelled mail is found too."""
        try:
            typ, rows = self.imap.list()
        except imaplib.IMAP4.error:
            return "INBOX"
        for raw in rows or []:
            line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
            if "\\All" in line:
                m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"(\S+)\s*$", line)
                if m:
                    return f'"{m.group(1)}"'
        return "INBOX"

    def search(self, since: date) -> list[str]:
        """Message ids (UIDs) of emails since `since` that may hold a statement, oldest first."""
        try:
            typ, data = self.imap.uid("SEARCH", "X-GM-RAW", f'"{gmail_query(since)}"')
        except imaplib.IMAP4.error:
            typ, data = self.imap.uid("SEARCH", f"SINCE {since:%d-%b-%Y}")
        if typ != "OK" or not data or not data[0]:
            return []
        return data[0].decode().split()

    def size(self, uid: str) -> int:
        typ, data = self.imap.uid("FETCH", uid, "(RFC822.SIZE)")
        m = re.search(rb"RFC822\.SIZE (\d+)", data[0] if data and isinstance(data[0], bytes) else b"")
        return int(m.group(1)) if m else 0

    def headers(self, uids: list[str]) -> dict[str, tuple[int, bytes]]:
        """{uid: (size, a few header lines)} in a few round trips, without downloading the emails."""
        out: dict[str, tuple[int, bytes]] = {}
        for i in range(0, len(uids), 200):
            part = ",".join(uids[i : i + 200])
            typ, data = self.imap.uid(
                "FETCH", part, "(RFC822.SIZE BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM SUBJECT DATE)])"
            )
            for item in data or []:
                if not (isinstance(item, tuple) and len(item) == 2):
                    continue
                meta = item[0] if isinstance(item[0], bytes) else b""
                uid = re.search(rb"UID (\d+)", meta)
                size = re.search(rb"RFC822\.SIZE (\d+)", meta)
                if uid:
                    out[uid.group(1).decode()] = (int(size.group(1)) if size else 0, item[1])
        return {u: out[u] for u in uids if u in out}  # oldest first, as searched

    def fetch(self, uid: str) -> bytes:
        """The whole email. BODY.PEEK keeps it unread."""
        typ, data = self.imap.uid("FETCH", uid, "(BODY.PEEK[])")
        for part in data or []:
            if isinstance(part, tuple) and len(part) == 2:
                return part[1]
        return b""

    def close(self) -> None:
        try:
            self.imap.logout()
        except Exception:  # noqa: BLE001, S110 - closing anyway
            pass


def open_mailbox(address: str, password: str) -> GmailImap:
    """Sign in. Tests replace this with a fake mailbox."""
    return GmailImap(address, password)
