"""Statements from Gmail: find the statement emails your banks, cards and brokers send, and import them.

Laptop only. Signed in with a Gmail app password, kept encrypted with your PIN like saved statement passwords,
so checks run only while hisabh is unlocked. Each statement goes in as its own monthly import (undo it from
Import or Settings); emails are only read, never changed.

What happens to each attachment:
- imported: read and added to the account it belongs to;
- already: nothing new (you added it before, or it repeats rows you have);
- password: locked, and none of your saved passwords opens it (add it once in Import with “Remember”);
- no_account: a statement for none of your accounts, or for more than one that look alike;
A first statement for an account, or one older than its history here, is added as history (its own starting
balance), like an earlier year in Import.
- problem: the reader couldn't use it (the reason is shown).
Files that aren't statements (invoices, tickets) are skipped without a note.
"""

from __future__ import annotations

import email
import email.policy
import email.utils
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select

from pfos import config
from pfos.db.models import Account, ImportBatch, ImportFile, Setting
from pfos.db.session import session_scope
from pfos.importers import files as F
from pfos.importers import registry
from pfos.mail import gmail
from pfos.services import imports as svc
from pfos.services import vault

log = logging.getLogger(__name__)

ADDRESS, SECRET, ON = "mail_address", "mail_secret", "mail_on"  # first version: one mailbox (moved to BOXES)
BOXES = "mail_boxes"  # [{"address", "secret"}]: every Gmail you connected; the secret is encrypted with the PIN
LAST_CHECK, LAST_ERROR, SEEN, LOG = "mail_last_check", "mail_last_error", "mail_seen", "mail_log"
RULES = "mail_rules"  # [{"from", "subject", "account"}]: your answers for emails like this (account None = skip)
DAYS = 400  # how far back each check looks (emails already handled are skipped without downloading)
HEADER_CHUNK = 50  # email headers asked for at a time: small, so one slow answer costs little
VERSION, CURRENT = "mail_version", "2"  # 2: old and first statements are imported, so look at every email again
EVERY_HOURS = 4
KEEP_SEEN, KEEP_LOG = 4000, 60
WAIT_STATUSES = ("password", "no_account")  # tried again next time (you may save a password or add the account)

CARD_SIGNS = re.compile(r"card\s*(number|no)|amount\s+due|minimum\s+(amount\s+)?due|credit\s+limit", re.I)
BANK_SIGNS = re.compile(r"statement\s+of\s+account|account\s*(number|no)|savings|closing\s+balance", re.I)
STATEMENT_SIGNS = re.compile(r"statement|amount\s+due|closing\s+balance|opening\s+balance|contract\s+note", re.I)
# emails about trading, not statements hisabh reads (exchange balance mails, contract notes, margin statements)
NOT_STATEMENTS = re.compile(
    r"margin\s+statement|contract\s+note|retention\s+statement|securities\s+balance|funds\s*/\s*securities|"
    r"trades?\s+executed|obligation|bill\s+of\s+supply|funds\s*&\s*securities|holding\s+cum\s+transaction|"
    r"mtf\s+position|funding\s+statement|\breceipt\b|\binvoice\b|do'?s\s+and\s+don'?ts",
    re.I,
)
# exchanges and depositories (their emails are notices and balance confirmations) and payment receipts
NOT_STATEMENT_SENDERS = ("nse.co.in", "bseindia.in", "nsdl.co.in", "cdslindia", "cdslstatement", "stripe.com")
STOP_WORDS = {
    "bank", "card", "credit", "debit", "savings", "saving", "account", "current", "salary", "the", "of", "and",
    "india", "limited", "ltd", "my", "first", "new", "old", "joint", "main", "mutual", "fund", "funds", "equity",
    "stocks", "shares", "investments", "investment", "wallet", "statement", "pay",
}  # fmt: skip


# ------------------------------------------------------------------ settings on a session
def _get(s, key: str, default: str = "") -> str:
    row = s.get(Setting, key)
    return row.value if row else default


def _put(s, key: str, value: str) -> None:
    row = s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))


def _json(s, key: str, default):
    try:
        return json.loads(_get(s, key) or "null") or default
    except ValueError:
        return default


class SecretRef:
    """The app password's setting row, shaped like a saved password, so a PIN change re-encrypts it too."""

    def __init__(self, row: Setting):
        self.row = row

    @property
    def ciphertext(self) -> str:
        return self.row.value

    @ciphertext.setter
    def ciphertext(self, value: str) -> None:
        self.row.value = value


class BoxSecretRef:
    """One mailbox's app password inside the BOXES list, shaped like a saved password."""

    def __init__(self, row: Setting, i: int):
        self.row, self.i = row, i

    @property
    def ciphertext(self) -> str:
        return json.loads(self.row.value)[self.i]["secret"]

    @ciphertext.setter
    def ciphertext(self, value: str) -> None:
        boxes = json.loads(self.row.value)
        boxes[self.i]["secret"] = value
        self.row.value = json.dumps(boxes)


def secret_rows(s) -> list:
    """Everything this feature keeps encrypted with the PIN: the app passwords and your details for locked files."""
    from pfos.services.pw_guess import DETAILS

    _boxes(s)  # move a first-version mailbox into the list first
    out: list = [SecretRef(r) for r in (s.get(Setting, DETAILS),) if r and r.value]
    row = s.get(Setting, BOXES)
    if row and row.value:
        out += [BoxSecretRef(row, i) for i in range(len(json.loads(row.value)))]
    return out


def _boxes(s) -> list[dict]:
    """The connected mailboxes (a mailbox connected with the first version is moved into the list)."""
    boxes = _json(s, BOXES, [])
    if not boxes and _get(s, ADDRESS) and _get(s, SECRET):
        boxes = [{"address": _get(s, ADDRESS), "secret": _get(s, SECRET)}]
        _put(s, BOXES, json.dumps(boxes))
        _put(s, ADDRESS, "")
        _put(s, SECRET, "")
    return boxes


# ------------------------------------------------------------------ connect
def clean_password(text: str) -> str:
    """Google shows app passwords as four groups of four letters: the spaces don't matter."""
    return re.sub(r"\s+", "", text or "")


def connect(address: str, password: str) -> None:
    """Sign in once to check, then keep the address and the encrypted app password. Raises ValueError with what
    to do when it doesn't work."""
    address, password = (address or "").strip().lower(), clean_password(password)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        raise ValueError("Enter your Gmail address.")
    if len(password) < 12:
        raise ValueError("Enter the 16-letter app password Google showed you (not your Google password).")
    if not vault.is_unlocked():
        raise ValueError("Unlock hisabh with your PIN first.")
    try:
        gmail.open_mailbox(address, password).close()
    except gmail.LoginFailed:
        raise ValueError(
            "Gmail didn't accept this. Use an app password (16 letters) made for this address, not your Google "
            "password. App passwords need 2-Step Verification turned on in your Google account."
        ) from None
    except gmail.CantReach as e:
        raise ValueError(f"{e} Check the internet connection and try again.") from None
    with session_scope() as s:
        boxes = [b for b in _boxes(s) if b["address"] != address]  # connecting again replaces its password
        _put(s, BOXES, json.dumps([*boxes, {"address": address, "secret": vault.encrypt(password)}]))
        _put(s, ON, "1")
        _put(s, LAST_ERROR, "")
        _put(s, LAST_CHECK, "")  # look at the new mailbox soon


def disconnect(address: str | None = None) -> None:
    """Forget one mailbox (or all). What was imported stays (undo it from the list if you want)."""
    with session_scope() as s:
        boxes = [b for b in _boxes(s) if address is not None and b["address"] != address.strip().lower()]
        _put(s, BOXES, json.dumps(boxes))
        if not boxes:
            _put(s, ON, "")
        _put(s, LAST_ERROR, "")


def is_on(s) -> bool:
    return _get(s, ON) == "1" and bool(_boxes(s))


# ------------------------------------------------------------------ which account
def _words(a: Account) -> set[str]:
    text = f"{a.institution} {a.name}".lower()
    return {w for w in re.findall(r"[a-z]{3,}", text) if w not in STOP_WORDS}


def _score(a: Account, text: str, hints: str) -> int:
    low = f"{text}\n{hints}".lower()
    n = 0
    if a.last4 and re.search(rf"(?<!\d){re.escape(a.last4)}(?!\d)", text):
        n += 4
    if any(re.search(rf"\b{re.escape(w)}\b", low) for w in _words(a)):
        n += 2
    card, bank = bool(CARD_SIGNS.search(text)), bool(BANK_SIGNS.search(text))
    if a.kind == "credit_card":
        n += 1 if card and not bank else (-3 if bank and not card else 0)
    elif a.kind == "bank":
        n += 1 if bank and not card else (-3 if card and not bank else 0)
    return n


def _detected(text: str) -> str | None:
    """The source whose own reader recognises this first page, if any."""
    for p in registry.ALL_PDF:
        p = cast(Any, p)
        try:
            if p.can_parse(text):
                return p.source
        except Exception:  # noqa: BLE001, S112 — a reader that can't look at this text
            continue
    return None


def _best(pool: list[Account], text: str, hints: str, floor: int) -> Account | None:
    scored = sorted(((_score(a, text, hints), a.id, a) for a in pool), key=lambda x: (-x[0], x[1]))
    if not scored or scored[0][0] < floor or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return scored[0][2]


def pick_account(accounts: list[Account], kind: str, text: str, hints: str) -> Account | None:
    """The one account this file belongs to, or None when it's for none of them or it can't tell which.
    `hints`: the sender and file name."""
    active = [a for a in accounts if not a.is_archived]
    if kind == F.PDF:
        detected = _detected(text)
        own = [a for a in active if a.source_parser == detected] if detected else []
        if own:
            return own[0] if len(own) == 1 else _best(own, text, hints, floor=1)
        # not recognised by any reader's first-page test: any account that reads statements, by name and digits
        pool = [a for a in active if a.source_parser in registry.SUPPORTED]
    else:
        pool = [a for a in active if a.source_parser in registry.TABULAR_OK or a.source_parser == "indmoney_equity"]
    return _best(pool, text, hints, floor=2)


def _text_of(opened: F.OpenedFile) -> str:
    try:
        if opened.kind == F.PDF:
            from pfos.importers.pdf_text import first_page_text

            return first_page_text(opened.data)
        from pfos.importers.tabular import read_rows

        return "\n".join(" ".join(str(c) for c in row) for row in read_rows(opened.kind, opened.data)[:60])
    except Exception:  # noqa: BLE001 — unreadable: not a statement we can use
        return ""


# ------------------------------------------------------------------ one attachment
@dataclass
class Outcome:
    status: str
    account: str = ""
    added: int = 0
    note: str = ""
    batch: int | None = None
    period: str = ""


def _open(s, name: str, data: bytes) -> F.OpenedFile | None:
    """Open the file, trying your saved statement passwords if it's locked. None if none opens it."""
    try:
        return F.open_file(name, data, None)
    except F.PasswordRequired:
        pass
    for _row, pw in svc._saved_passwords(s, None):
        try:
            return F.open_file(name, data, pw)
        except (F.WrongPassword, F.PasswordRequired):
            continue
    from pfos.services import pw_guess

    got = pw_guess.open_with_details(s, name, data, None)
    return got[0] if got else None


def _drop(s, b: ImportBatch) -> None:
    """Throw away a one-file import that won't be kept: its stored copies, then the import (its files go with it)."""
    for f in b.files:
        try:
            Path(f.stored_path).unlink()
        except OSError:
            pass
    s.delete(b)
    s.flush()


def _guess_from_hints(accounts: list[Account], hints: str) -> list[Account]:
    """For a file that can't be opened: the accounts the sender, subject or file name points to."""
    tokens = re.findall(r"[a-z]+", hints.lower())  # "axisbank" in an address counts for Axis
    hits = [
        a
        for a in accounts
        if not a.is_archived
        and a.source_parser != registry.MANUAL
        and (
            any(tok.startswith(w) for w in _words(a) for tok in tokens)
            or (a.last4 and re.search(rf"(?<!\d){re.escape(a.last4)}(?!\d)", hints))
        )
    ]
    return hits


_MONTHS = r"jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(t(ember)?)?|oct(ober)?|nov(ember)?|dec(ember)?"


def subject_pattern(subject: str) -> str:
    """The part of a subject that repeats every month: dates, months and numbers taken out."""
    x = re.sub(rf"\b({_MONTHS})\b", "#", (subject or "").lower())
    x = re.sub(r"[x*]*\d[\dx*/.:-]*", "#", x)
    return re.sub(r"\s+", " ", re.sub(r"#(\W*#)+", "#", x)).strip()


def rule_for(s, sender: str, subject: str) -> dict | None:
    pat = subject_pattern(subject)
    for r in _json(s, RULES, []):
        if r.get("from") == sender and r.get("subject") == pat:
            return r
    return None


def is_noise(sender: str, subject: str, name: str) -> bool:
    """Trading and exchange emails that come with locked PDFs but aren't statements hisabh reads."""
    domain = sender.rpartition("@")[2]
    return any(d in domain for d in NOT_STATEMENT_SENDERS) or bool(NOT_STATEMENTS.search(f"{subject} {name}"))


def _tidy_log(s) -> None:
    """Drop lines that no longer apply: emails now skipped as noise (the search no longer finds them, so they'd
    stay forever), and waiting lines from before files were kept (still-waiting emails come back with a file)."""
    old = _json(s, LOG, [])
    keep = [
        e
        for e in old
        if not is_noise(e.get("from", ""), e.get("subject", ""), e.get("file", ""))
        and not (e.get("status") in WAIT_STATUSES and not e.get("locked"))
    ]
    if len(keep) != len(old):
        _put(s, LOG, json.dumps(keep))


def take_attachment(s, name: str, data: bytes, hints: str, rule: dict | None = None) -> Outcome:
    """Find the account for one attached file and import it on its own (see the module notes). `rule`: your
    answer for emails like this one (its account, or skip)."""
    if rule is not None and rule.get("account") is None:
        return Outcome("skip")
    try:
        opened = _open(s, name, data)
    except Exception:  # noqa: BLE001 — not a file the app can open (an image saved as .pdf, a damaged file)
        return Outcome("skip")
    if opened is None:
        # only worth asking about when it looks like the statement of one of your accounts
        guess = _guess_from_hints(list(s.scalars(select(Account))), hints)
        if not guess:
            return Outcome("skip")
        return Outcome(
            "password",
            account=guess[0].name if len(guess) == 1 else "",
            note="Locked, and none of your saved passwords opens it. Add it once in Import with “Remember” ticked.",
        )
    text = _text_of(opened)
    if not text.strip():
        return Outcome("skip")
    accounts = list(s.scalars(select(Account)))
    acct = s.get(Account, rule["account"]) if rule else None
    acct = acct or pick_account(accounts, opened.kind, text, hints)
    if acct is None:
        detected = _detected(text) if opened.kind == F.PDF else None
        if detected:
            label = registry.LABELS.get(detected, detected)
            return Outcome("no_account", note=f"A {label} statement for an account that isn't in hisabh yet.")
        if STATEMENT_SIGNS.search(text) and _looks_financial(text):
            return Outcome("no_account", note="A statement, but it isn't clear which of your accounts it's for.")
        return Outcome("skip")
    has_history = s.scalar(
        select(ImportFile.id).where(ImportFile.account_id == acct.id, ImportFile.status == "committed").limit(1)
    )
    # a first statement, or one older than the history here, goes in as history (its own starting balance);
    # anything newer as a monthly statement
    out = _import_one(s, acct, name, data, "monthly" if has_history else "initial")
    if out.status == "older":
        out = _import_one(s, acct, name, data, "initial")
        if out.status == "imported":
            out.note = " ".join(x for x in ("Added as earlier history.", out.note) if x)
    return out


def _import_one(s, acct: Account, name: str, data: bytes, mode: str) -> Outcome:
    """One file as its own import (so it can be undone alone). `mode`: monthly, or initial for history."""
    b = ImportBatch(mode=mode, status="collecting")
    s.add(b)
    s.flush()
    try:
        f = svc.add_file(s, b, acct, name, data)
    except svc.ImportError_:
        _drop(s, b)
        return Outcome("already", account=acct.name)
    if f.status == "needs_password":
        _drop(s, b)
        return Outcome("password", account=acct.name, note="Locked, and none of your saved passwords opens it.")
    if f.status == "failed":
        note = f.error
        _drop(s, b)
        return Outcome("problem", account=acct.name, note=note)
    summary = svc.process_batch(s, b)
    target = s.get(Account, f.account_id)  # the file may have been moved to the account it belongs to
    period = f"{f.period_from:%d %b} – {f.period_to:%d %b %Y}" if f.period_from and f.period_to else ""
    if f.status != "parsed":
        note = f.error or "The reader couldn't use this file."
        _drop(s, b)
        return Outcome("problem", account=target.name, note=note, period=period)
    if mode == "monthly" and f.period_from and target.opening_date and f.period_from < target.opening_date:
        _drop(s, b)
        return Outcome("older", account=target.name, period=period)
    if not f.n_new:
        _drop(s, b)
        return Outcome("already", account=target.name, period=period)
    try:
        r = svc.commit_batch(s, b)
    except svc.ImportError_ as e:
        _drop(s, b)
        return Outcome("problem", account=target.name, note=str(e), period=period)
    notes = (summary.get("accounts", {}).get(str(target.id)) or {}).get("notes") or []
    return Outcome("imported", account=target.name, added=r["added"], note=" ".join(notes), batch=b.id, period=period)


def _looks_financial(text: str) -> bool:
    return bool(re.search(r"(₹|rs\.?|inr)\s*\d|balance|amount", text, re.I))


# ------------------------------------------------------------------ one email
def _attachments(msg) -> list[tuple[str, bytes]]:
    out = []
    for part in msg.walk():
        name = part.get_filename()
        if not name or part.is_multipart():
            continue
        if Path(name).suffix.lower().lstrip(".") not in gmail.FILES:
            continue
        data = part.get_payload(decode=True)
        if data:
            out.append((Path(name).name, data))
    return out


def _key(msg, uid: str) -> str:
    raw = (msg.get("Message-ID") or f"uid:{uid}").strip()
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


def _sender(msg) -> str:
    return email.utils.parseaddr(str(msg.get("From") or ""))[1].lower()


def _sent_on(msg) -> str:
    try:
        return email.utils.parsedate_to_datetime(str(msg.get("Date"))).date().isoformat()
    except (TypeError, ValueError):
        return ""


# ------------------------------------------------------------------ a check
@dataclass
class Result:
    emails: int = 0
    imported: int = 0
    added: int = 0
    already: int = 0
    waiting: int = 0
    other: int = 0
    error: str = ""
    entries: list = field(default_factory=list)


_running = threading.Lock()


def check(today: date | None = None) -> Result:
    """Look through the last DAYS days of email and import the statements. One check at a time."""
    if not _running.acquire(blocking=False):
        return Result(error="A check is already running.")
    day = today or date.today()
    try:
        _progress.update(total=0, done=0, imported=0, step="Signing in to Gmail", now="", started=time.time())
        return _check(day)
    except Exception as e:  # noqa: BLE001 — say what stopped it, instead of spinning with no answer
        log.exception("Gmail check stopped")
        return _finish(Result(), f"The check stopped: {e}", day)
    finally:
        _progress.update(step="", now="")
        _running.release()


def is_checking() -> bool:
    return _running.locked()


# what the running check is doing, for the screen (one check at a time, so one dict)
_progress: dict = {"total": 0, "done": 0, "imported": 0, "step": "", "now": "", "started": 0.0}


def _check(today: date) -> Result:
    res = Result()
    stopped = ""
    with session_scope() as s:
        if not is_on(s):
            return res
        boxes = _boxes(s)
        if _get(s, VERSION) != CURRENT:
            # emails passed over before as "older than its history" or "first statement" are imported now
            _put(s, SEEN, "[]")
            _put(s, LOG, json.dumps([e for e in _json(s, LOG, []) if e.get("status") not in ("first", "older")]))
            _put(s, VERSION, CURRENT)
        seen = set(_json(s, SEEN, []))
        _tidy_log(s)
    if not vault.is_unlocked():
        res.error = "locked"
        return res
    problems = []
    for b in boxes:
        try:
            why = _check_box(b["address"], b["secret"], seen, res, today, many=len(boxes) > 1)
        except Exception as e:  # noqa: BLE001 — one mailbox's trouble doesn't stop the others
            log.exception("Gmail: checking %s stopped", b["address"])
            why = f"The check stopped: {e}"
        if why:
            problems.append(f"{b['address']}: {why}" if len(boxes) > 1 else why)
    stopped = " ".join(problems)
    if res.imported:
        from pfos.services import import_followup

        _progress["step"] = "Linking transfers and card payments"
        try:
            import_followup.run()
        except Exception:  # noqa: BLE001 — the rows are in; linking runs again on the next import
            log.exception("Gmail: follow-up after import failed")
    return _finish(res, stopped, today)


def _check_box(address: str, secret: str, seen: set, res: Result, today: date, many: bool) -> str:
    """Read one mailbox. Returns what went wrong, if anything."""
    stopped = ""
    try:
        password = vault.decrypt(secret)
    except Exception:  # noqa: BLE001 — encrypted with another PIN (a restored backup): connect again
        return "Connect this Gmail again: the saved app password can't be opened with this PIN."
    _progress.update(total=0, done=0, step=f"Signing in to {address}" if many else "Signing in to Gmail")
    try:
        box = gmail.open_mailbox(address, password)
    except gmail.LoginFailed:
        return "Gmail no longer accepts the app password. Make a new one and connect again."
    except gmail.CantReach as e:
        return str(e)
    where = f" in {address}" if many else ""

    def again(do):
        """Run `do(box)`; if Gmail times out, sign in afresh once and try again (a timed-out connection is dead)."""
        nonlocal box
        try:
            return do(box)
        except Exception as e:  # noqa: BLE001
            log.warning("Gmail: timed out or failed (%s); signing in again", e)
            box.close()
            box = gmail.open_mailbox(address, password)
            return do(box)

    slow = (
        "Gmail is answering very slowly right now ({e}). Nothing is lost: what was read is kept and the rest is "
        "read on the next check. If it keeps happening, check the laptop's internet connection."
    )
    try:
        _progress["step"] = f"Searching for statement emails{where}"
        try:
            uids = again(lambda b: b.search(today - timedelta(days=DAYS)))
        except Exception as e:  # noqa: BLE001
            return slow.format(e=e)
        todo = []
        for i in range(0, len(uids), HEADER_CHUNK):  # only the headers: handled emails aren't downloaded
            _progress["step"] = f"Found {len(uids)} possible emails; skipping the ones already looked at ({i} done)"
            part = uids[i : i + HEADER_CHUNK]
            try:
                heads = again(lambda b, part=part: b.headers(part))
            except Exception as e:  # noqa: BLE001 — read what was found so far; the rest next time
                log.warning("Gmail: couldn't read email headers: %s", e)
                stopped = slow.format(e=e)
                break
            for uid, (size, head) in heads.items():
                key = _key(email.message_from_bytes(head, policy=email.policy.default), f"{address}/{uid}")
                if key not in seen and size <= gmail.MAX_MESSAGE:
                    todo.append(uid)
        if stopped and not todo:
            return stopped
        _progress.update(total=len(todo), done=0, step=f"Reading statement emails{where}")
        failures = 0
        for uid in todo:
            try:
                raw = box.fetch(uid)
            except Exception as e:  # noqa: BLE001 — a timed-out connection can't be used again: sign in afresh
                log.warning("Gmail: download timed out or failed (%s); signing in again", e)
                box.close()
                try:
                    box = gmail.open_mailbox(address, password)
                    raw = box.fetch(uid)
                except Exception as e2:  # noqa: BLE001 — leave this email for the next check
                    log.warning("Gmail: couldn't download a message: %s", e2)
                    _progress["done"] += 1
                    failures += 1
                    if failures >= 3:
                        stopped = (
                            f"Gmail stopped answering after {_progress['done']} of {len(todo)} emails ({e2}). "
                            "What was read is kept; the rest are read on the next check."
                        )
                        break
                    continue
            failures = 0
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            _progress["now"] = str(msg.get("Subject") or "")[:80]
            entries, done = _take_email(msg, res, address)
            if done:
                seen.add(_key(msg, f"{address}/{uid}"))
            subject = str(msg.get("Subject") or "")[:100]
            handled = {(n, subject) for n, _ in _attachments(msg)}
            _record(entries, seen, handled)  # saved as it goes: the list fills while the check runs
            _progress["done"] += 1
            _progress["imported"] = res.imported
    finally:
        box.close()
    return stopped


def _take_email(msg, res: Result, mailbox: str = "") -> tuple[list, bool]:
    """Import every attachment of one email. Returns (list lines, whether the email is finished with)."""
    entries: list = []
    done = True
    files = _attachments(msg)
    if files:
        res.emails += 1
    for name, data in files:
        hints = f"{_sender(msg)} {msg.get('Subject') or ''} {name}"
        if is_noise(_sender(msg), str(msg.get("Subject") or ""), name):
            continue
        try:
            with session_scope() as s:
                out = take_attachment(s, name, data, hints, rule_for(s, _sender(msg), str(msg.get("Subject") or "")))
        except Exception as e:  # noqa: BLE001 — record it and go on with the next file
            log.exception("Gmail: importing %s failed", name)
            out = Outcome("problem", note=f"Something went wrong reading it: {e}")
        if out.status in WAIT_STATUSES:
            done = False
        _count(res, out)
        res.entries.append(out)
        if out.status != "skip":
            entries.append(
                {
                    "checked": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "sent": _sent_on(msg),
                    "from": _sender(msg),
                    "subject": str(msg.get("Subject") or "")[:100],
                    "file": name,
                    "status": out.status,
                    "account": out.account,
                    "added": out.added,
                    "note": out.note,
                    "batch": out.batch,
                    "period": out.period,
                    "mailbox": mailbox,
                    **(_keep_locked(msg, data) if out.status in WAIT_STATUSES else {}),
                }
            )
    return entries, done


# ------------------------------------------------------------------ locked files: what the email says, unlock once
def _locked_dir() -> Path:
    d = svc.statements_dir() / "_mail_locked"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _keep_locked(msg, data: bytes) -> dict:
    """Keep a locked file here (so it opens without downloading it again) and what the email says about its
    password, e.g. “The password is your PAN in capitals”."""
    token = hashlib.sha256(data).hexdigest()[:20]
    (_locked_dir() / token).write_bytes(data)
    return {"locked": token, "hint": password_hint(msg), "key": _key(msg, "")}


def password_hint(msg) -> str:
    """The sentences of the email that explain the password (banks always say what it's made of)."""
    try:
        body = msg.get_body(preferencelist=("plain", "html"))
        text = body.get_content() if body else ""
    except Exception:  # noqa: BLE001 — an odd email: no hint
        return ""
    if "<" in text and ">" in text:
        import html

        text = html.unescape(re.sub(r"(?is)<(script|style).*?</\1>|<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text)
    said = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if re.search(r"password|protected|to open", x, re.I)]
    return " ".join(said[:3])[:400]


def _retry_locked(s, e: dict, password: str | None = None, rule: dict | None = None) -> bool:
    """Try a kept locked file again (with `password`, or with your saved passwords and details). Updates the list
    line `e` in place; True if it's no longer waiting for a password."""
    path = _locked_dir() / str(e.get("locked") or "")
    if not e.get("locked") or not path.exists():
        return False
    data = path.read_bytes()
    if password is not None:
        try:
            F.open_file(e["file"], data, password)
        except (F.WrongPassword, F.PasswordRequired):
            raise ValueError("That password doesn't open this file.") from None
        acct = s.scalar(select(Account).where(Account.name == e.get("account"))) if e.get("account") else None
        known = [pw for _, pw in svc._saved_passwords(s, None)]
        if password not in known:
            from pfos.db.models import SavedPassword

            s.add(SavedPassword(account_id=acct.id if acct else None, ciphertext=vault.encrypt(password)))
            s.flush()
    out = take_attachment(s, e["file"], data, f"{e.get('from', '')} {e.get('subject', '')} {e['file']}", rule)
    if out.status == "password" or (out.status in WAIT_STATUSES and rule is None):
        return False
    if out.status == "skip" and rule is not None:  # you said these aren't statements: the line goes
        e["status"] = "dropped"
        path.unlink(missing_ok=True)
        return True
    e.update(
        status=out.status if out.status != "skip" else "problem",
        account=out.account or e.get("account", ""),
        added=out.added,
        note=out.note if out.status != "skip" else "Opened, but it isn't a statement hisabh can read.",
        batch=out.batch,
        period=out.period,
        checked=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        locked="",
        hint="",
    )
    path.unlink(missing_ok=True)
    return True


def retry_locked(password: str | None = None, token: str | None = None) -> dict:
    """Open waiting locked files: one with the password you typed (`token`), then every other one with your saved
    passwords and details (one bank's password often opens its other emails too). Returns counts."""
    opened = imported = 0
    with session_scope() as s:
        entries = _json(s, LOG, [])
        seen = set(_json(s, SEEN, []))
        waiting = [e for e in entries if e.get("status") in WAIT_STATUSES and e.get("locked")]
        if token:
            first = next((e for e in waiting if e["locked"] == token), None)
            if first is None:
                raise ValueError("That file isn't waiting any more. Press Check now.")
            waiting.remove(first)
            waiting.insert(0, first)
        for i, e in enumerate(waiting):
            if e["status"] != "password" and not (token and i == 0):
                continue  # a file that opened but has no account: waits for your answer, not a password
            if _retry_locked(s, e, password if (token and i == 0) else None):
                opened += 1
                imported += e["status"] == "imported"
                if e.get("key"):
                    seen.add(e["key"])
        _put(s, LOG, json.dumps([e for e in entries if e.get("status") != "dropped"]))
        _put(s, SEEN, json.dumps(sorted(seen)[-KEEP_SEEN:]))
    if imported:
        from pfos.services import import_followup

        try:
            import_followup.run()
        except Exception:  # noqa: BLE001
            log.exception("Gmail: follow-up after import failed")
    return {"opened": opened, "imported": imported}


def _record(entries: list, seen: set, handled: set | None = None) -> None:
    """Save the new list lines and the handled emails. `handled`: (file, subject) of the email just read, whose
    earlier lines go (a file waiting again, or now skipped, doesn't stay listed twice)."""
    with session_scope() as s:
        gone = (handled or set()) | {(e["file"], e["subject"]) for e in entries}
        old = _json(s, LOG, [])
        kept = [e for e in old if (e.get("file"), e.get("subject")) not in gone]
        if entries or len(kept) != len(old):
            _put(s, LOG, json.dumps((entries[::-1] + kept)[:KEEP_LOG]))
        _put(s, SEEN, json.dumps(sorted(seen)[-KEEP_SEEN:]))


def _count(res: Result, out: Outcome) -> None:
    if out.status == "imported":
        res.imported += 1
        res.added += out.added
    elif out.status == "already":
        res.already += 1
    elif out.status in WAIT_STATUSES:
        res.waiting += 1
    elif out.status != "skip":
        res.other += 1


def _finish(res: Result, error: str, today: date) -> Result:
    res.error = error
    with session_scope() as s:
        _put(s, LAST_ERROR, error)
        _put(s, LAST_CHECK, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return res


# ------------------------------------------------------------------ state for the screen
def state() -> dict:
    with session_scope() as s:
        entries = _json(s, LOG, [])
        undone = {
            b.id
            for b in s.scalars(
                select(ImportBatch).where(ImportBatch.id.in_([e["batch"] for e in entries if e.get("batch")]))
            )
            if b.status == "undone"
        }
        for e in entries:
            e["undone"] = e.get("batch") in undone
        return {
            "available": config.DEVICE != "phone",
            "connected": bool(_boxes(s)),
            "addresses": [b["address"] for b in _boxes(s)],
            "on": is_on(s),
            "address": ", ".join(b["address"] for b in _boxes(s)),
            "lastCheck": _get(s, LAST_CHECK),
            "error": _get(s, LAST_ERROR),
            "checking": is_checking(),
            "progress": {k: v for k, v in _progress.items() if k != "started"}
            | {"seconds": int(time.time() - _progress["started"]) if is_checking() else 0},
            "unlocked": vault.is_unlocked(),
            "everyHours": EVERY_HOURS,
            "days": DAYS,
            "log": entries,
            "details": _details_summary(s),
            "accounts": [
                {"id": a.id, "name": a.name}
                for a in s.scalars(select(Account).order_by(Account.name))
                if not a.is_archived and a.source_parser != registry.MANUAL
            ],
            "rules": len(_json(s, RULES, [])),
        }


def assign(token: str, account_id: int | None) -> dict:
    """Your answer for a waiting email: which account it's for (or None: not a statement, skip). Remembered for
    emails from the same sender with the same subject (dates and numbers aside), and used now for every waiting
    one like it. Returns {"done", "imported"}."""
    done = imported = 0
    with session_scope() as s:
        entries = _json(s, LOG, [])
        seen = set(_json(s, SEEN, []))
        first = next((e for e in entries if e.get("locked") == token), None)
        if first is None:
            raise ValueError("That email isn't waiting any more. Press Check now.")
        if account_id is not None and s.get(Account, account_id) is None:
            raise ValueError("That account no longer exists.")
        rule = {
            "from": first.get("from", ""),
            "subject": subject_pattern(first.get("subject", "")),
            "account": account_id,
        }
        rules = [r for r in _json(s, RULES, []) if (r.get("from"), r.get("subject")) != (rule["from"], rule["subject"])]
        _put(s, RULES, json.dumps([*rules, rule]))
        alike = [
            e
            for e in entries
            if e.get("locked")
            and e.get("status") in WAIT_STATUSES
            and e.get("from") == rule["from"]
            and subject_pattern(e.get("subject", "")) == rule["subject"]
        ]
        for e in alike:
            if _retry_locked(s, e, rule=rule):
                done += 1
                imported += e["status"] == "imported"
                if e.get("key") and e["status"] not in WAIT_STATUSES:
                    seen.add(e["key"])
        _put(s, LOG, json.dumps([e for e in entries if e.get("status") != "dropped"]))
        _put(s, SEEN, json.dumps(sorted(seen)[-KEEP_SEEN:]))
    if imported:
        from pfos.services import import_followup

        try:
            import_followup.run()
        except Exception:  # noqa: BLE001
            log.exception("Gmail: follow-up after import failed")
    return {"done": done, "imported": imported}


def forget_rules() -> None:
    with session_scope() as s:
        _put(s, RULES, "[]")


def _details_summary(s) -> dict:
    from pfos.services import pw_guess

    return pw_guess.summary(s)


def undo(batch_id: int) -> int:
    """Take back one statement imported from Gmail. Returns how many rows were removed."""
    with session_scope() as s:
        if batch_id not in {e.get("batch") for e in _json(s, LOG, [])}:
            raise ValueError("That import didn't come from Gmail.")
        b = s.get(ImportBatch, batch_id)
        if b is None:
            raise ValueError("That import no longer exists.")
        try:
            n = svc.undo_batch(s, b)
        except svc.ImportError_ as e:
            raise ValueError(str(e)) from None
        from pfos.services import investments as inv_svc

        inv_svc.sync_booked_gains(s)
        inv_svc.sync_us_value(s)
    return n


# ------------------------------------------------------------------ in the background
_wake = threading.Event()
_thread: threading.Thread | None = None


def _due() -> bool:
    with session_scope() as s:
        if not is_on(s):
            return False
        last = _get(s, LAST_CHECK)
    if not vault.is_unlocked():
        return False
    if not last:
        return True
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= timedelta(hours=EVERY_HOURS)
    except ValueError:
        return True


def _loop() -> None:
    while True:
        _wake.wait(timeout=600)
        _wake.clear()
        try:
            if _due():
                check()
        except Exception:  # noqa: BLE001 — never let the background check stop
            log.exception("Gmail check failed")
        time.sleep(1)


def start() -> None:
    """Checks every few hours while the app runs (laptop only), and soon after you unlock it."""
    global _thread
    if config.DEVICE == "phone" or _thread is not None:
        return
    _thread = threading.Thread(target=_loop, name="gmail-statements", daemon=True)
    _thread.start()


def kick() -> None:
    """Look now if a check is due (called after you unlock the app)."""
    _wake.set()


def check_soon() -> bool:
    """Check now in the background (the Check now button). False if one is already running."""
    if is_checking():
        return False
    threading.Thread(target=check, name="gmail-check-now", daemon=True).start()
    return True
