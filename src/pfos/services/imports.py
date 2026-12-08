"""Import pipeline (BR §5.5): collect files → process (parse, validate, de-duplicate, classify, starting
balances) → owner reviews the summary → commit (or undo).

Two modes:
- initial: a full history (e.g. 12 monthly PDFs per account). Starting balance (t=0) of each account comes from
  its earliest statement (old or new); files must join up month to month. An earlier year ADDS history: only
  earlier files whose whole period is covered again are replaced (D59); partial overlaps are de-duplicated.
- monthly: add one new statement per account; only new rows are added (+/−), starting balances untouched.
"""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from pfos import config, settings_store
from pfos.db.models import (
    Account,
    Holding,
    ImportBatch,
    ImportFile,
    InvestmentOrder,
    SavedPassword,
    Transaction,
)
from pfos.domain.calculations import account_balance
from pfos.importers import files as F
from pfos.importers import registry
from pfos.importers.base import ParsedRow, ParseError, fingerprints
from pfos.services import vault
from pfos.tagging import learned
from pfos.tagging.builtin_rules import owner_aliases
from pfos.tagging.counterparty import extract as extract_cp

MAX_BYTES = 40 * 1024 * 1024
PAY_METHOD = [
    (r"^UPI|/UPI", "upi"),
    (r"^IMPS", "imps"),
    (r"^NEFT", "neft"),
    (r"^NACH|ACH", "nach"),
    (r"^POS|CARD", "card"),
    (r"ATM|CASH", "cash"),
]


class ImportError_(Exception):
    pass


def statements_dir() -> Path:
    d = config.DATA_DIR / "statements"
    d.mkdir(parents=True, exist_ok=True)
    return d


def now():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ batches
def open_batch(s, mode: str) -> ImportBatch:
    b = s.scalar(
        select(ImportBatch)
        .where(ImportBatch.mode == mode, ImportBatch.status.in_(("collecting", "processed")))
        .order_by(ImportBatch.id.desc())
    )
    if not b:
        b = ImportBatch(mode=mode, status="collecting")
        s.add(b)
        s.flush()
    return b


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[-120:]


def _ext(kind: str, name: str) -> str:
    return {"pdf": ".pdf", "xlsx": ".xlsx", "xls": ".xls", "csv": ".csv", "html": ".html"}.get(
        kind, Path(name).suffix or ".bin"
    )


def _saved_passwords(s, account_id):
    rows = list(
        s.scalars(select(SavedPassword).order_by(SavedPassword.account_id != account_id, SavedPassword.id.desc()))
    )
    out = []
    for r in rows:
        try:
            out.append((r, vault.decrypt(r.ciphertext)))
        except Exception:
            continue
    return out


def _route_to_right_account(s, f: ImportFile, opened: F.OpenedFile):
    """If a PDF clearly belongs to another of your accounts (e.g. CoinDCX report under Cash), move it there."""
    if opened.kind != F.PDF:
        return None
    acct = s.get(Account, f.account_id)
    parser = registry.PDF_PARSERS.get(acct.source_parser or "")
    from pfos.importers.pdf_text import first_page_text

    try:
        if parser and parser.can_parse(first_page_text(opened.data)):
            return None
        detected = registry.detect_pdf_source(opened.data)
    except Exception:
        return None
    if not detected or detected == acct.source_parser:
        return None
    target = registry.owner_account_for(detected, s.scalars(select(Account)))
    if target and target.id != acct.id:
        f.account_id = target.id
        return f"{f.original_name} looks like a {registry.LABELS.get(detected, detected)} file, so it was moved from {acct.name} to {target.name}."
    return None


def _not_this_account(s, f: ImportFile, opened: F.OpenedFile) -> str:
    """A PDF added to a bank or card with its own reader that is clearly ANOTHER known source's statement (its
    reader recognises it) and belongs to none of your accounts: not read, with a message saying so. When the
    file is recognised by nothing, the account's own reader decides when it reads it (a quick first-page test
    misses some real statements, so it is never used to refuse a file). General-reader accounts take any file."""
    if opened.kind != F.PDF:
        return ""
    acct = s.get(Account, f.account_id)
    if registry.PDF_PARSERS.get(acct.source_parser or "") is None:
        return ""
    from pfos.importers.pdf_text import first_page_text

    try:
        if registry.PDF_PARSERS[acct.source_parser].can_parse(first_page_text(opened.data)):
            return ""
        detected = registry.detect_pdf_source(opened.data)
    except Exception:  # noqa: BLE001 — can't tell: read it as usual
        return ""
    if not detected or detected == acct.source_parser:
        return ""
    return (
        f"Not read: {f.original_name} looks like it's from {registry.LABELS.get(detected, detected)}, not from "
        f"{registry.LABELS.get(acct.source_parser or '', acct.name)}, so it doesn't belong to {acct.name}. "
        "If it's from an account you haven't added yet, use “Add another account” above, then add the file there."
    )


OTHER_ACCOUNT_HINT = " If it's from an account you haven't added yet, add that account first and add the file there."


def _store_opened(f: ImportFile, opened: F.OpenedFile):
    folder = statements_dir() / str(f.account_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{f.file_hash[:10]}_{_safe(Path(f.original_name).stem)}{_ext(opened.kind, f.original_name)}"
    path.write_bytes(opened.data)
    f.stored_path, f.kind, f.status, f.error = str(path), opened.kind, "stored", ""


def add_file(s, batch: ImportBatch, account: Account, name: str, data: bytes) -> ImportFile:
    if len(data) > MAX_BYTES:
        raise ImportError_(f"{name} is larger than 40 MB.")
    if not data:
        raise ImportError_(f"{name} is empty.")
    h = hashlib.sha256(data).hexdigest()
    dup = s.scalar(
        select(ImportFile).where(
            ImportFile.file_hash == h,
            ImportFile.account_id == account.id,
            ImportFile.status.notin_(("replaced", "undone", "unsupported", "failed")),
        )
    )
    if dup:
        raise ImportError_(f"{name} was already added ({dup.original_name}).")
    f = ImportFile(batch=batch, account_id=account.id, original_name=name, stored_path="", file_hash=h)
    s.add(f)
    s.flush()
    if batch.status == "processed":
        batch.status = "collecting"
    try:
        opened = F.open_file(name, data, None)
        f.error = ""
        moved = _route_to_right_account(s, f, opened)
        _store_opened(f, opened)
        if moved:
            f.error = moved
        elif wrong := _not_this_account(s, f, opened):
            f.status, f.error = "failed", wrong
        return f
    except F.PasswordRequired:
        pass
    except Exception as e:  # damaged file etc.
        f.status, f.error = "failed", f"Couldn't open this file: {e}"
        return f
    for row, pw in _saved_passwords(s, account.id):
        try:
            opened = F.open_file(name, data, pw)
            row.last_used_at = now()
            moved = _route_to_right_account(s, f, opened)
            _store_opened(f, opened)
            if moved:
                f.error = moved
            elif wrong := _not_this_account(s, f, opened):
                f.status, f.error = "failed", wrong
            return f
        except (F.WrongPassword, F.PasswordRequired):
            continue
    from pfos.services import pw_guess

    got = pw_guess.open_with_details(s, name, data, account.id)  # your PAN, birth date… in the usual patterns
    if got:
        opened = got[0]
        moved = _route_to_right_account(s, f, opened)
        _store_opened(f, opened)
        if moved:
            f.error = moved
        elif wrong := _not_this_account(s, f, opened):
            f.status, f.error = "failed", wrong
        return f
    # keep the locked original until a password is given
    pending = statements_dir() / "_locked"
    pending.mkdir(exist_ok=True)
    p = pending / f"{h[:16]}{Path(name).suffix}"
    p.write_bytes(data)
    f.stored_path, f.status, f.error = str(p), "needs_password", "Password needed"
    return f


def kept_files(s) -> list:
    """Files stored earlier (status 'unsupported') whose source can be read now."""
    out = []
    for f in s.scalars(
        select(ImportFile).where(ImportFile.status.in_(("unsupported", "failed"))).order_by(ImportFile.id)
    ):
        acct = s.get(Account, f.account_id)
        if f.batch.status in ("committed", "undone") and registry.is_supported(acct.source_parser or "generic_bank"):
            out.append(f)
    return out


def read_kept_files(s) -> tuple:
    """Move kept files into an open initial import so the new readers process them. Returns (batch, count).

    Accounts that already have imported data keep it: the initial import replaces data only for the accounts
    whose files are in it, and these accounts had none (their files were only kept)."""
    files = kept_files(s)
    if not files:
        return None, 0
    b = open_batch(s, "initial")
    for f in files:
        f.batch_id = b.id
        f.status, f.error = "stored", ""
    b.status = "collecting"
    s.flush()
    s.expire(b)
    return b, len(files)


def submit_password(s, f: ImportFile, password: str, remember: bool = True) -> bool:
    locked = Path(f.stored_path)
    data = locked.read_bytes()
    try:
        opened = F.open_file(f.original_name, data, password)
    except (F.WrongPassword, F.PasswordRequired):
        f.error = "Wrong password. Try again."
        return False
    moved = _route_to_right_account(s, f, opened)
    _store_opened(f, opened)
    if moved:
        f.error = moved
    elif wrong := _not_this_account(s, f, opened):
        f.status, f.error = "failed", wrong
    try:
        locked.unlink()
    except OSError:
        pass
    if remember:
        known = [pw for _, pw in _saved_passwords(s, f.account_id)]
        if password not in known:
            s.add(SavedPassword(account_id=f.account_id, ciphertext=vault.encrypt(password), last_used_at=now()))
    return True


def remove_file(s, f: ImportFile):
    if f.status == "committed":
        raise ImportError_("Committed files can't be removed; undo the import instead.")
    try:
        Path(f.stored_path).unlink()
    except OSError:
        pass
    s.delete(f)


# ------------------------------------------------------------------ processing
def _categories(s):
    from pfos.parakh.categories import ids_by_name

    return ids_by_name(s)


def _pay_method(narr):
    u = narr.upper()
    for rx, m in PAY_METHOD:
        if re.search(rx, u):
            return m
    return "other"


def _merge_ranges(ranges):
    out = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1] + timedelta(days=1):
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _classify_row(r: ParsedRow, acct: Account, aliases, rmap=None, cats_by_id=None):
    """One line through the Parakh engine: platform report type, then layers L1 my rules ... L8 (D42)."""
    from pfos.parakh.engine import decide

    extra = r.extra or {}
    preset = (extra["txn_type"], extra.get("category")) if extra.get("txn_type") else None
    return decide(r.narration, r.direction, r.amount_paise, aliases, acct.kind, rmap, cats_by_id, preset)


def _aliases():
    return owner_aliases(settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""))


def _kind(f: ImportFile) -> str:
    return json.loads(f.extra_json or "{}").get("kind", "statement")


def _split_old_files(s, acct_id, new_files) -> tuple:
    """(replace, keep) among the account's committed files for an initial import (D59).

    An old file is replaced only when its whole period sits inside the new files' periods (the same month or
    year imported again, e.g. a corrected statement). Everything else is kept, so adding an earlier year adds
    history instead of wiping the newer months. Partial overlaps are kept and de-duplicated by fingerprint."""
    new_ranges = _merge_ranges([(f.period_from, f.period_to or f.period_from) for f in new_files if f.period_from])
    replace, keep = [], []
    for o in s.scalars(select(ImportFile).where(ImportFile.account_id == acct_id, ImportFile.status == "committed")):
        if o.period_from is None:
            (replace if any(f.period_from is None for f in new_files) else keep).append(o)
            continue
        o_to = o.period_to or o.period_from
        inside = any(a <= o.period_from and o_to <= b for a, b in new_ranges)
        (replace if inside else keep).append(o)
    return replace, keep


def _fingerprints_of(s, acct_id, file_ids) -> set:
    if not file_ids:
        return set()
    return set(
        s.scalars(
            select(Transaction.fingerprint).where(
                Transaction.account_id == acct_id,
                Transaction.import_id.in_(file_ids),
                Transaction.fingerprint.is_not(None),
            )
        )
    )


def _snapshot_adjust(s, acct: Account, f: ImportFile) -> int:
    """Holdings snapshot (e.g. mutual funds): add the change in invested value since the app's balance."""
    s.flush()
    for o in s.scalars(
        select(ImportFile).where(
            ImportFile.account_id == acct.id, ImportFile.id != f.id, ImportFile.status == "committed"
        )
    ):
        if (
            _kind(o) == "statement"
            and o.period_from
            and o.opening_paise is not None
            and o.period_from <= f.period_to <= (o.period_to or o.period_from)
        ):
            return 0  # D80: that statement's own transactions already explain the value on this date
    txns = list(s.scalars(select(Transaction).where(Transaction.account_id == acct.id)))
    diff = f.closing_paise - account_balance(acct, txns, f.period_to)
    if not diff:
        return 0
    s.add(
        Transaction(
            account_id=acct.id,
            date=f.period_to,
            amount_paise=abs(diff),
            direction="in" if diff > 0 else "out",
            txn_type="investment" if diff > 0 else "investment_withdrawal",
            raw_narration=f"Holdings snapshot {f.period_to:%d %b %Y}: invested value now ₹{f.closing_paise / 100:,.2f}",
            fingerprint=hashlib.sha256(f"snap|{acct.id}|{f.id}".encode()).hexdigest(),
            import_id=f.id,
            tag_source="builtin_rule",
            tag_confidence=1.0,
            review_status="auto_ok",
            note="Rule: Holdings snapshot change",
        )
    )
    s.flush()
    return 1


def recompute_account(s, acct: Account) -> None:
    """After files are added or replaced: t = 0 from the earliest committed statement, snapshot changes
    rebuilt in date order, holdings from the latest report that has them (D59)."""
    s.flush()
    files = sorted(
        s.scalars(select(ImportFile).where(ImportFile.account_id == acct.id, ImportFile.status == "committed")),
        key=lambda x: (x.period_from or date.min, x.id),
    )
    stmts = [f for f in files if _kind(f) != "orders" and f.opening_paise is not None and f.period_from]
    first = stmts[0] if stmts else None
    if first:
        acct.opening_balance_paise = first.opening_paise
        acct.opening_date = first.period_from
    snaps = sorted(
        [f for f in files if _kind(f) == "snapshot" and f.period_to and f.closing_paise is not None],
        key=lambda x: (x.period_to, x.id),
    )
    if snaps:
        for t in s.scalars(
            select(Transaction).where(
                Transaction.account_id == acct.id,
                Transaction.import_id.in_([f.id for f in snaps]),
                Transaction.raw_narration.like("Holdings snapshot%"),
            )
        ):
            s.delete(t)
        s.flush()
        tx_ranges = [(f.period_from, f.period_to or f.period_from) for f in stmts if _kind(f) == "statement"]
        for f in snaps:
            # D80: a transaction statement (e.g. the detailed CAS) already explains the value on that date
            if f is not first and not any(a <= f.period_to <= b for a, b in tx_ranges):
                _snapshot_adjust(s, acct, f)
    with_holdings = [f for f in files if json.loads(f.extra_json or "{}").get("holdings")]
    if with_holdings:
        latest = max(with_holdings, key=lambda x: (x.period_to or date.min, _kind(x) == "statement", x.id))
        for h in s.scalars(select(Holding).where(Holding.account_id == acct.id)):
            s.delete(h)
        s.flush()
        for h in json.loads(latest.extra_json)["holdings"]:
            s.add(
                Holding(
                    account_id=acct.id,
                    identifier=h["identifier"],
                    name=h.get("name", ""),
                    quantity=str(h.get("quantity", "0")),
                    invested_paise=h.get("invested_paise", 0),
                    current_paise=h.get("current_paise"),
                    as_of=latest.period_to,
                    import_file_id=latest.id,
                )
            )
    s.flush()


def restore_replaced_history(s) -> int:
    """One-time fix (D59): files that an earlier-year initial import replaced although their months were not
    imported again come back. Newest first; a file whose whole period is already covered stays replaced, and
    partial overlaps are de-duplicated by fingerprint."""
    restored = 0
    cats, aliases = _categories(s), _aliases()
    for acct in s.scalars(select(Account)):
        committed = list(
            s.scalars(select(ImportFile).where(ImportFile.account_id == acct.id, ImportFile.status == "committed"))
        )
        ranges = [(f.period_from, f.period_to or f.period_from) for f in committed if f.period_from]
        cands = sorted(
            s.scalars(
                select(ImportFile).where(
                    ImportFile.account_id == acct.id,
                    ImportFile.status == "replaced",
                    ImportFile.period_from.is_not(None),
                )
            ),
            key=lambda x: -x.id,
        )
        changed = False
        for f in cands:
            f_to = f.period_to or f.period_from
            if any(a <= f.period_from and f_to <= b for a, b in _merge_ranges(ranges)):
                continue  # its whole period is already there
            seen = set(
                s.scalars(
                    select(Transaction.fingerprint).where(
                        Transaction.account_id == acct.id, Transaction.fingerprint.is_not(None)
                    )
                )
            )
            _insert_rows(s, acct, f, seen, cats, aliases)
            _store_investment_extras(s, acct, f)
            f.status = "committed"
            ranges.append((f.period_from, f_to))
            restored += 1
            changed = True
        if changed:
            recompute_account(s, acct)
    return restored


FORMATS = {"pdf": "PDF", "csv": "CSV", "xlsx": "Excel", "xls": "Excel", "html": "HTML", "txt": "Text"}


def to_read(batch: ImportBatch) -> list[ImportFile]:
    """The files Process reads, in the order shown (a locked file waits for its password)."""
    return [f for f in batch.files if f.status != "needs_password"]


def read_file(s, f: ImportFile) -> str:
    """Read one file of a batch: parse and check it against its own balances. Returns its new status.
    Nothing is saved to transactions; the batch-wide checks are `check_batch`."""
    f.rows_json, f.extra_json, f.n_new, f.n_duplicate = "[]", "{}", 0, 0
    acct = s.get(Account, f.account_id)
    source = acct.source_parser or "generic_bank"
    if not registry.is_supported(source):
        f.status, f.error = "unsupported", f"No reader for {registry.LABELS.get(source, source)} yet. File kept."
        f.n_rows = 0
        return f.status
    try:
        opened = F.OpenedFile(f.kind, Path(f.stored_path).read_bytes(), False)
        moved = _route_to_right_account(s, f, opened)
        if moved:
            acct = s.get(Account, f.account_id)
            source = acct.source_parser or "generic_bank"
        elif wrong := _not_this_account(s, f, opened):  # never read into the wrong account
            f.status, f.error, f.n_rows = "failed", wrong, 0
            return f.status
        st = registry.parse(source, opened)
    except ParseError as e:
        msg = str(e)
        if msg.startswith("This doesn't look like"):  # not this account's statement, it seems
            msg += OTHER_ACCOUNT_HINT
        f.status, f.error, f.n_rows = "failed", msg, 0
        return f.status
    except Exception as e:  # noqa: BLE001 — show any parser crash to the owner, never lose the file
        f.status, f.error, f.n_rows = "failed", f"Couldn't read this file ({type(e).__name__}: {e}).", 0
        return f.status
    today = date.today()
    f.period_from = st.period_from
    f.period_to = min(st.period_to, today) if st.period_to else None  # report periods can end in the future
    f.opening_paise, f.closing_paise = st.opening_paise, st.closing_paise
    f.rows_json = json.dumps([r.to_json() for r in st.rows])
    f.warnings_json, f.errors_json = json.dumps(st.warnings), json.dumps(st.errors)
    f.extra_json = json.dumps(
        {
            "kind": st.kind,
            "liability": st.liability,
            "holdings": st.holdings,
            "orders": st.orders,
            "notes": st.notes,
        }
    )
    f.n_rows = len(st.rows) or len(st.holdings) or len(st.orders)
    f.status = "parsed" if st.ok else "failed"
    f.error = "" if st.ok else f"{len(st.errors)} check(s) failed — see details."
    return f.status


def process_batch(s, batch: ImportBatch) -> dict:
    """Read every file, then check the batch. Nothing is saved to transactions yet."""
    for f in to_read(batch):
        read_file(s, f)
    return check_batch(s, batch)


def check_batch(s, batch: ImportBatch) -> dict:
    """After the files are read: de-duplicate, classify, find gaps and compute starting balances."""
    aliases = _aliases()
    rmap = learned.rules_map(s)
    by_account = defaultdict(list)
    for f in batch.files:  # read, whether or not its own checks passed (a file that could not be read is not)
        if f.status in ("parsed", "failed") and f.extra_json not in ("", "{}"):
            by_account[f.account_id].append(f)

    summary = {"accounts": {}, "ready": True}
    for acct_id, files in by_account.items():
        acct = s.get(Account, acct_id)
        files.sort(key=lambda x: (x.period_from or date.min, x.id))
        existing = set()
        keep = []
        if batch.mode == "initial":
            replace, keep = _split_old_files(s, acct_id, [f for f in files if f.status == "parsed"])
            existing = _fingerprints_of(s, acct_id, [k.id for k in keep])
        if batch.mode == "monthly":
            existing = set(
                s.scalars(
                    select(Transaction.fingerprint).where(
                        Transaction.account_id == acct_id, Transaction.fingerprint.is_not(None)
                    )
                )
            )
        seen = set(existing)
        notes, info_notes, n_new_total, n_dup_total = [], [], 0, 0
        cls_counts = defaultdict(int)
        prev = None
        kinds = set()
        for f in files:
            extra = json.loads(f.extra_json or "{}")
            kinds.add(extra.get("kind", "statement"))
            for n in extra.get("notes", []):
                if n not in info_notes:
                    info_notes.append(n)
            rows = [ParsedRow.from_json(r) for r in json.loads(f.rows_json)]
            fps = fingerprints(acct_id, rows)
            new = dup = 0
            for r, fp in zip(rows, fps):
                if fp in seen:
                    dup += 1
                    continue
                seen.add(fp)
                new += 1
                c = _classify_row(r, acct, aliases, rmap)
                cls_counts["review" if c.review_status == "needs_review" else "auto"] += 1
                if c.rule.startswith("Your rule"):
                    cls_counts["learned"] += 1
            f.n_new, f.n_duplicate = new, dup
            n_new_total += new
            n_dup_total += dup
            is_statement = extra.get("kind", "statement") == "statement"
            if is_statement and prev and f.status == "parsed" and prev.status == "parsed":
                if f.period_from and prev.period_to and f.period_from > prev.period_to + timedelta(days=1):
                    notes.append(
                        f"Missing statement: {prev.period_to + timedelta(days=1):%d %b %Y} – "
                        f"{f.period_from - timedelta(days=1):%d %b %Y}."
                    )
                elif (
                    f.opening_paise is not None
                    and prev.closing_paise is not None
                    and f.opening_paise != prev.closing_paise
                ):
                    notes.append(
                        f"{f.original_name}: opening ₹{f.opening_paise / 100:,.2f} doesn't match previous "
                        f"closing ₹{prev.closing_paise / 100:,.2f}."
                    )
            if is_statement:
                prev = f
        parsed = [f for f in files if f.status == "parsed"]
        failed = [f for f in files if f.status == "failed"]
        info = {
            "name": acct.name,
            "files": len(files),
            "failed": len(failed),
            "new": n_new_total,
            "duplicates": n_dup_total,
            "auto": cls_counts["auto"],
            "review": cls_counts["review"],
            "learned": cls_counts["learned"],
            "notes": notes,
            "info": info_notes,
            "kind": "/".join(sorted(kinds)),
        }
        if parsed:
            info["from"] = (
                min(f.period_from for f in parsed if f.period_from).isoformat()
                if any(f.period_from for f in parsed)
                else None
            )
            info["to"] = (
                max(f.period_to for f in parsed if f.period_to).isoformat()
                if any(f.period_to for f in parsed)
                else None
            )
            stmts = [f for f in parsed if json.loads(f.extra_json or "{}").get("kind", "statement") != "orders"]
            first = stmts[0] if stmts else None
            last = stmts[-1] if stmts else None
            if batch.mode == "initial":
                kept_stmts = [k for k in keep if _kind(k) != "orders" and k.opening_paise is not None and k.period_from]
                cands = [f for f in stmts if f.opening_paise is not None and f.period_from] + kept_stmts
                t0 = min(cands, key=lambda x: x.period_from) if cands else None
                if t0:
                    info["t0_date"] = t0.period_from.isoformat()
                    info["t0_opening"] = t0.opening_paise
                info["closing"] = last.closing_paise if last else None
                if keep:
                    info_notes.append(
                        f"Keeps {len(keep)} earlier imported file(s) for other periods; "
                        f"replaces {len(replace)} covering the same period."
                    )
                    info["info"] = info_notes
            else:
                txns = list(s.scalars(select(Transaction).where(Transaction.account_id == acct_id)))
                snap = [f for f in parsed if json.loads(f.extra_json or "{}").get("kind") == "snapshot"]
                if snap:
                    latest = snap[-1]
                    now_bal = account_balance(acct, txns, latest.period_to)
                    info["snapshot_change"] = latest.closing_paise - now_bal
                    info["closing"] = latest.closing_paise
                elif first:
                    before = account_balance(acct, txns, first.period_from - timedelta(days=1))
                    info["app_balance_before"] = before
                    info["statement_opening"] = first.opening_paise
                    if first.opening_paise is not None and before != first.opening_paise:
                        notes.append(
                            f"App balance before this statement is ₹{before / 100:,.2f} but the statement opens "
                            f"at ₹{first.opening_paise / 100:,.2f}. A statement may be missing, or the starting "
                            "balance is off."
                        )
                    info["closing"] = last.closing_paise
        if failed:
            summary["ready"] = False
        summary["accounts"][str(acct_id)] = info
    pending = [f for f in batch.files if f.status == "needs_password"]
    if pending or any(f.status == "failed" for f in batch.files):
        summary["ready"] = False
    summary["failed_files"] = sum(1 for f in batch.files if f.status == "failed")
    summary["needs_password"] = len(pending)
    summary["unsupported"] = sum(1 for f in batch.files if f.status == "unsupported")
    batch.summary_json = json.dumps(summary)
    batch.status = "processed"
    batch.processed_at = now()
    return summary


# ------------------------------------------------------------------ commit / undo
def new_row(s, acct: Account, r: ParsedRow, fp: str, cats: dict, aliases, rmap, import_id: int | None):
    """A line from a parsed row, sorted by your rules, the built-in rules and recurring series (not yet added).
    Returns (line, decision, category id): record the decision once the line has an id."""
    c = _classify_row(r, acct, aliases, rmap)
    cp = extract_cp(r.narration)
    cat_id = getattr(c, "category_id", None) or (cats.get(c.category) if c.category else None)
    from_rule = c.rule.startswith("Your rule")
    t = Transaction(
        counterparty_key=cp.key,
        counterparty_name=cp.name[:80],
        counterparty_kind=cp.kind,
        account_id=acct.id,
        date=r.date,
        value_date=r.value_date,
        amount_paise=r.amount_paise,
        direction=r.direction,
        txn_type=c.txn_type,
        category_id=cat_id,
        description="",
        raw_narration=r.narration,
        payment_method=_pay_method(r.narration)
        if acct.kind != "credit_card"
        else ("upi" if "UPI" in r.narration.upper() else "card"),
        reference=r.reference[:100],
        fingerprint=fp,
        import_id=import_id,
        tag_source="learned_rule" if from_rule else ("builtin_rule" if c.rule != "No rule matched" else "none"),
        tag_confidence=c.confidence,
        review_status=c.review_status,
        is_emi_conversion=bool((r.extra or {}).get("emi_conversion")),
        note=f"Rule: {c.rule}",
        series_id=int(c.source_ref[7:]) if c.source_ref.startswith("series:") else None,
    )
    return t, c, cat_id


def _insert_rows(s, acct: Account, f: ImportFile, seen: set, cats: dict, aliases, rmap=None) -> int:
    from pfos.sms import capture

    rows = [ParsedRow.from_json(r) for r in json.loads(f.rows_json or "[]")]
    rmap = learned.rules_map(s) if rmap is None else rmap
    n = 0
    decided = []  # (transaction, decision, category id): recorded once the rows have ids
    for r, fp in zip(rows, fingerprints(acct.id, rows)):
        if fp in seen:
            continue
        seen.add(fp)
        t, c, cat_id = new_row(s, acct, r, fp, cats, aliases, rmap, f.id)
        capture.replace_with_statement_row(s, t)  # the SMS line for this payment, if any, gives way to it
        s.add(t)
        decided.append((t, c, cat_id))
        n += 1
    if decided:
        from pfos.parakh.record import record

        s.flush()
        for t, c, cat_id in decided:
            if t.tag_source != "manual":  # your answer carried over from its SMS line is not a rule's decision
                record(s, t, c, cat_id)
    return n


def _store_investment_extras(s, acct: Account, f: ImportFile):
    extra = json.loads(f.extra_json or "{}")
    if extra.get("holdings"):
        for h in s.scalars(select(Holding).where(Holding.account_id == acct.id)):
            s.delete(h)
        s.flush()
        for h in extra["holdings"]:
            s.add(
                Holding(
                    account_id=acct.id,
                    identifier=h["identifier"],
                    name=h.get("name", ""),
                    quantity=str(h.get("quantity", "0")),
                    invested_paise=h.get("invested_paise", 0),
                    current_paise=h.get("current_paise"),
                    as_of=f.period_to,
                    import_file_id=f.id,
                )
            )
    if extra.get("orders"):
        have = set(s.scalars(select(InvestmentOrder.order_ref).where(InvestmentOrder.account_id == acct.id)))
        for o in extra["orders"]:
            if o["order_ref"] in have:
                continue
            have.add(o["order_ref"])
            s.add(
                InvestmentOrder(
                    account_id=acct.id,
                    identifier=o["identifier"],
                    name=o.get("name", ""),
                    side=o["side"],
                    quantity=str(o["quantity"]),
                    price=str(o["price"]),
                    currency=o.get("currency", "INR"),
                    amount_minor=o["amount_minor"],
                    fees_minor=o.get("fees_minor", 0),
                    order_ref=o["order_ref"],
                    executed_at=date.fromisoformat(o["executed_at"]),
                    import_file_id=f.id,
                )
            )


def _remove_file_data(s, file_ids):
    if not file_ids:
        return
    for model, col in (
        (Transaction, Transaction.import_id),
        (InvestmentOrder, InvestmentOrder.import_file_id),
        (Holding, Holding.import_file_id),
    ):
        for x in s.scalars(select(model).where(col.in_(file_ids))):
            s.delete(x)
    s.flush()


def commit_batch(s, batch: ImportBatch, force: bool = False) -> dict:
    summary = json.loads(batch.summary_json or "{}")
    if batch.status != "processed":
        raise ImportError_("Process the files first.")
    if not summary.get("ready") and not force:
        raise ImportError_("Some files failed checks or need a password. Fix them, or confirm to import anyway.")
    aliases = _aliases()
    cats = _categories(s)
    by_account = defaultdict(list)
    for f in batch.files:
        if f.status == "parsed" or (force and f.status == "failed" and f.rows_json not in ("", "[]")):
            by_account[f.account_id].append(f)
    restore = {}
    added = 0
    for acct_id, files in by_account.items():
        acct = s.get(Account, acct_id)
        files.sort(key=lambda x: (x.period_from or date.min, x.id))
        if batch.mode == "initial":
            old_files, _keep = _split_old_files(s, acct_id, files)
            old_ids = [f.id for f in old_files]
            _remove_file_data(s, old_ids)
            for f in old_files:
                f.status = "replaced"
            restore[str(acct_id)] = {
                "opening": acct.opening_balance_paise,
                "date": acct.opening_date.isoformat(),
                "replaced": old_ids,
            }
            seen = set(
                s.scalars(
                    select(Transaction.fingerprint).where(
                        Transaction.account_id == acct_id, Transaction.fingerprint.is_not(None)
                    )
                )
            )
        else:
            seen = set(
                s.scalars(
                    select(Transaction.fingerprint).where(
                        Transaction.account_id == acct_id, Transaction.fingerprint.is_not(None)
                    )
                )
            )
        for f in files:
            added += _insert_rows(s, acct, f, seen, cats, aliases)
            _store_investment_extras(s, acct, f)
            extra = json.loads(f.extra_json or "{}")
            if batch.mode == "monthly" and extra.get("kind") == "snapshot" and f.closing_paise is not None:
                added += _snapshot_adjust(s, acct, f)
            f.status = "committed"
        if acct.kind == "credit_card":
            from pfos.services.transfers import drop_card_mirrors

            for f in files:
                if f.period_from:
                    drop_card_mirrors(s, acct.id, f.period_from, f.period_to or f.period_from)
        if batch.mode == "initial":
            recompute_account(s, acct)
    summary["restore"] = restore
    summary["added"] = added
    batch.summary_json = json.dumps(summary)
    batch.status = "committed"
    batch.committed_at = now()
    return summary


def undo_batch(s, batch: ImportBatch) -> int:
    if batch.status != "committed":
        raise ImportError_("Only committed imports can be undone.")
    ids = [f.id for f in batch.files]
    n = s.scalar(select(func.count()).select_from(Transaction).where(Transaction.import_id.in_(ids))) or 0
    _remove_file_data(s, ids)
    summary = json.loads(batch.summary_json or "{}")
    for f in batch.files:
        if f.status == "committed":
            f.status = "undone"
    batch.status = "undone"
    for acct_id, r in (summary.get("restore") or {}).items():
        acct = s.get(Account, int(acct_id))
        if acct:
            acct.opening_balance_paise = r["opening"]
            acct.opening_date = date.fromisoformat(r["date"])
        old = list(s.scalars(select(ImportFile).where(ImportFile.id.in_(r.get("replaced") or []))))
        if old and acct:
            seen = set(s.scalars(select(Transaction.fingerprint).where(Transaction.account_id == acct.id)))
            cats, aliases = _categories(s), _aliases()
            for f in sorted(old, key=lambda x: (x.period_from or date.min, x.id)):
                _insert_rows(s, acct, f, seen, cats, aliases)
                _store_investment_extras(s, acct, f)
                f.status = "committed"
        if acct and batch.mode == "initial":
            recompute_account(s, acct)
    return n


# ------------------------------------------------------------------ coverage
def coverage(s) -> dict:
    """{account_id: {"ranges": [(from, to)], "to": date|None, "gaps": [(from, to)]}} from committed files."""
    out = {}
    rows = s.execute(
        select(ImportFile.account_id, ImportFile.period_from, ImportFile.period_to, ImportFile.extra_json).where(
            ImportFile.status == "committed", ImportFile.period_from.is_not(None)
        )
    ).all()
    by, snaps = defaultdict(list), defaultdict(list)
    for a, f, t, extra in rows:
        by[a].append((f, t or f))
        if json.loads(extra or "{}").get("kind") == "snapshot":
            snaps[a].append(t or f)
    for a, ds in snaps.items():  # holdings snapshots are points in time: the value is known between them
        ds = sorted(ds)
        by[a].extend(zip(ds, ds[1:]))
    for a, ranges in by.items():
        merged = _merge_ranges(ranges)
        gaps = [
            (merged[i][1] + timedelta(days=1), merged[i + 1][0] - timedelta(days=1)) for i in range(len(merged) - 1)
        ]
        out[a] = {"ranges": merged, "from": merged[0][0], "to": merged[-1][1], "gaps": gaps}
    return out
