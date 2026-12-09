"""Import screens: initial (full history by bucket) and monthly update."""

import json
from datetime import date, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select

from pfos.db.models import Account, ImportBatch, ImportFile
from pfos.db.session import session_scope
from pfos.importers import registry
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc

router = APIRouter(prefix="/import")

BUCKETS = [
    ("Banks", lambda a: a.kind == "bank"),
    ("Credit cards", lambda a: a.kind == "credit_card"),
    ("Indian stocks & ETFs", lambda a: a.asset_class == "in_stocks"),
    ("Mutual funds", lambda a: a.asset_class == "mutual_funds"),
    ("US stocks", lambda a: a.asset_class == "us_stocks"),
    ("Crypto", lambda a: a.kind == "crypto" or a.asset_class == "crypto"),
    ("Other", None),
]
MODES = {"initial": "Initial import", "monthly": "Monthly update"}


def _buckets(accounts):
    used, out = set(), []
    for label, test in BUCKETS:
        items = [a for a in accounts if a.id not in used and a.kind not in ("fd",) and (test is None or test(a))]
        if test is None:
            items = [a for a in items if a.kind not in ("fd",)]
        used.update(a.id for a in items)
        if items:
            out.append((label, items))
    return out


def _go(url, msg=""):
    return RedirectResponse(
        url + (("&" if "?" in url else "?") + "msg=" + msg.replace(" ", "+") if msg else ""), status_code=303
    )


@router.post("/kept")
def read_kept():
    with session_scope() as s:
        b, n = svc.read_kept_files(s)
    if not n:
        return _go("/import", "No kept files to read.")
    return _go(
        "/import/initial",
        f"Moved {n} kept file(s) here. Add any missing files (e.g. US stocks, CoinDCX), then Process.",
    )


def batch_context(s, mode: str) -> dict:
    accts = acct_svc.list_accounts(s)
    b = svc.open_batch(s, mode)
    names = {a.id: a.name for a in accts}
    files_by_acct = {}
    for f in b.files:
        files_by_acct.setdefault(f.account_id, []).append(f)
    return {
        "mode": mode,
        "mode_label": MODES[mode],
        "b": b,
        "buckets": _buckets(accts),
        "files": files_by_acct,
        "summary": json.loads(b.summary_json or "{}"),
        "log": [file_view(f, names) for f in b.files],
        "to_read": [f.id for f in svc.to_read(b)],
        "supported": {a.id: registry.is_supported(a.source_parser or "generic_bank") for a in accts},
        "labels": registry.LABELS,
        "json": json,
    }


STATUS_WORDS = {
    "stored": "Waiting to be read",
    "parsed": "Read",
    "failed": "Read, with problems",
    "needs_password": "Needs its password",
    "unsupported": "Kept, no reader yet",
    "committed": "Imported",
    "replaced": "Replaced",
}


def file_view(f: ImportFile, names: dict[int, str]) -> dict:
    """One line of the reading log beside the files."""
    ok = f.status in ("parsed", "committed")
    return {
        "id": f.id,
        "name": f.original_name,
        "format": svc.FORMATS.get(f.kind, (f.kind or "file").upper()),
        "account": names.get(f.account_id, ""),
        "status": f.status,
        "words": STATUS_WORDS.get(f.status, f.status.replace("_", " ")),
        "ok": ok,
        "rows": f.n_rows or 0,
        "period": (f"{f.period_from:%d %b %Y} to {f.period_to:%d %b %Y}" if f.period_from and f.period_to else ""),
        "error": f.error or "",
    }


def _page(mode: str) -> str:
    """Where the batch page lives."""
    return f"/import/{mode}"


@router.post("/batch/{batch_id}/upload/{account_id}")
async def upload(request: Request, batch_id: int, account_id: int):
    form = await request.form()
    uploads = [u for u in form.getlist("files") if getattr(u, "filename", "")]
    msgs = []
    with session_scope() as s:
        b, a = s.get(ImportBatch, batch_id), s.get(Account, account_id)
        if not b or not a or b.status not in ("collecting", "processed"):
            return RedirectResponse("/import", status_code=303)
        mode = b.mode
        for u in uploads:
            data = await u.read()
            try:
                f = svc.add_file(s, b, a, u.filename, data)
                if f.status == "needs_password":
                    msgs.append(f"{u.filename}: password needed")
                elif f.status == "failed":
                    msgs.append(f.error)
            except svc.ImportError_ as e:
                msgs.append(str(e))
    note = f"Added {len(uploads)} file(s) to {a.name}." + (" " + " ".join(msgs) if msgs else "")
    return _go(_page(mode), note)


@router.post("/file/{file_id}/password")
async def password(request: Request, file_id: int):
    form = await request.form()
    with session_scope() as s:
        f = s.get(ImportFile, file_id)
        if not f:
            return RedirectResponse("/import", status_code=303)
        mode = f.batch.mode
        ok = svc.submit_password(s, f, form.get("password", ""), bool(form.get("remember")))
    return _go(_page(mode), "Unlocked." if ok else "Wrong password for that file.")


@router.post("/file/{file_id}/remove")
def remove(file_id: int):
    with session_scope() as s:
        f = s.get(ImportFile, file_id)
        if not f:
            return RedirectResponse("/import", status_code=303)
        mode = f.batch.mode
        try:
            svc.remove_file(s, f)
        except svc.ImportError_ as e:
            return _go(_page(mode), str(e))
    return _go(_page(mode), "File removed.")


@router.post("/batch/{batch_id}/process")
def process(batch_id: int):
    with session_scope() as s:
        b = s.get(ImportBatch, batch_id)
        if not b:
            return RedirectResponse("/import", status_code=303)
        svc.process_batch(s, b)
        mode = b.mode
    return RedirectResponse(f"{_page(mode)}#summary", status_code=303)


@router.post("/batch/{batch_id}/read/{file_id}")
def read_one(batch_id: int, file_id: int):
    """Read one file (the page calls this for each file in turn, to show progress)."""
    with session_scope() as s:
        f = s.get(ImportFile, file_id)
        if f is None or f.batch_id != batch_id or f.batch.status not in ("collecting", "processed"):
            return JSONResponse({"error": "That file is not in this import."}, status_code=404)
        svc.read_file(s, f)
        names = {a.id: a.name for a in s.scalars(select(Account))}
        return JSONResponse(file_view(f, names))


@router.post("/batch/{batch_id}/check")
def check(batch_id: int):
    """After every file is read: duplicates, gaps and balances across the batch."""
    with session_scope() as s:
        b = s.get(ImportBatch, batch_id)
        if b is None or b.status not in ("collecting", "processed"):
            return JSONResponse({"error": "This import is closed."}, status_code=404)
        svc.check_batch(s, b)
        mode = b.mode
        read = [f for f in b.files if f.status not in ("stored", "needs_password")]
        rows = sum(f.n_rows or 0 for f in read)
    msg = quote(f"Read {len(read)} file{'s' if len(read) != 1 else ''}: {rows} row{'s' if rows != 1 else ''}.")
    return JSONResponse({"next": f"{_page(mode)}?msg={msg}#summary"})


@router.post("/batch/{batch_id}/commit")
async def commit(request: Request, batch_id: int):
    form = await request.form()
    with session_scope() as s:
        b = s.get(ImportBatch, batch_id)
        if not b:
            return RedirectResponse("/import", status_code=303)
        mode = b.mode
        try:
            r = svc.commit_batch(s, b, force=bool(form.get("force")))
        except svc.ImportError_ as e:
            return RedirectResponse(f"{_page(mode)}?error={str(e).replace(' ', '+')}", status_code=303)
    from pfos.services import import_followup

    after = import_followup.run()
    linked, failed_n, started = after["linked"], after["failed"], after["tagging"]
    return _go(
        "/inbox" if started else "/import",
        f"Imported {r['added']} transactions."
        + (f" Linked {linked} transfer pair(s)." if linked else "")
        + (f" Set aside {failed_n} failed payment(s) that came back." if failed_n else "")
        + (" The local AI is now tagging the rest." if started else ""),
    )


@router.post("/batch/{batch_id}/undo")
def undo(batch_id: int):
    with session_scope() as s:
        b = s.get(ImportBatch, batch_id)
        if not b:
            return RedirectResponse("/import", status_code=303)
        try:
            n = svc.undo_batch(s, b)
            from pfos.services import investments as inv_svc

            inv_svc.sync_booked_gains(s)
            inv_svc.sync_us_value(s)
        except svc.ImportError_ as e:
            return _go("/import", str(e))
    return _go("/import", f"Import undone: removed {n} transactions.")


@router.get("/file/{file_id}/original")
def file_original(file_id: int):
    """D71: open the statement itself (decrypted copy kept in data/statements) — local only, behind the PIN."""
    from pathlib import Path

    from fastapi.responses import FileResponse

    from pfos import config

    with session_scope() as s:
        f = s.get(ImportFile, file_id)
        path = Path(f.stored_path) if f and f.stored_path else None
        name = f.original_name if f else ""
    root = (config.DATA_DIR / "statements").resolve()
    if not path or not path.exists() or root not in path.resolve().parents:
        return _go("/import", "The original file isn't on this laptop any more.")
    media = {
        ".pdf": "application/pdf",
        ".csv": "text/csv",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
    }
    return FileResponse(
        path,
        media_type=media.get(path.suffix.lower(), "application/octet-stream"),
        filename=name,
        content_disposition_type="inline",
    )


def _coverage_grid(accts, cov, n: int = 12, sms_days: dict | None = None, today: date | None = None):
    """Last n months x accounts, by day: how much of each month a statement covers (monthly, weekly or yearly,
    as read), how much only bank SMS cover (a day with at least one SMS counts), and what is still missing.
    A statement to 10 Nov fills a third of November. The month under way isn't missing: its statement comes
    after it ends. Cells: {"stmt", "sms", "gap"} as shares of the month, "state" and a label."""
    t = today or date.today()
    sms_days = sms_days or {}
    months = []
    y, m = t.year, t.month
    for _ in range(n):
        months.insert(0, (y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    rows = []
    for a in accts:
        c = cov.get(a.id)
        texted = sms_days.get(a.id, set())
        cells = []
        for y, m in months:
            first = date(y, m, 1)
            last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
            days = (last - first).days + 1
            label = f"{a.name}, {first.strftime('%B %Y')}"
            if not c or last < c["from"]:
                cells.append(
                    {"state": "none", "stmt": 0, "sms": 0, "gap": 0, "label": label + ": before the first statement"}
                )
                continue
            covered = {
                first + timedelta(days=i) for i in range(days) if _in_ranges(first + timedelta(days=i), c["ranges"])
            }
            stmt = len(covered)
            sms = sum(1 for d in texted if first <= d <= last and d <= t and d not in covered)
            to_come = (last - t).days if last > t else 0  # days of the month not here yet
            gap = max(0, days - stmt - sms - to_come)
            if first > t:
                state = "none"
            elif stmt >= days:
                state = "in"
            elif last >= t:
                state = "current"
            elif stmt == 0 and sms == 0:
                state = "gap"
            else:
                state = "part"
            bits = []
            if stmt:
                bits.append(f"statement for {stmt} of {days} days")
            if sms:
                bits.append(f"bank SMS on {sms} more day{'s' if sms != 1 else ''}")
            if state == "current":
                bits.append("this month: its statement comes after it ends")
            elif gap:
                bits.append(f"{gap} day{'s' if gap != 1 else ''} missing")
            cells.append(
                {
                    "state": state,
                    "stmt": round(stmt / days, 3),
                    "sms": round(sms / days, 3),
                    "gap": round(gap / days, 3) if state not in ("current", "none") else 0,
                    "label": f"{label}: " + ("; ".join(bits) or "nothing yet"),
                }
            )
        rows.append((a.name, cells))
    return [date(y, m, 1) for y, m in months], rows


def _in_ranges(d: date, ranges) -> bool:
    return any(f <= d <= t2 for f, t2 in ranges)


def sms_days(s) -> dict:
    """{account id: {dates}} with at least one payment read from a bank SMS."""
    from collections import defaultdict

    from pfos.db.models import Transaction
    from pfos.sms.capture import PREFIX

    out: dict = defaultdict(set)
    rows = s.execute(
        select(Transaction.account_id, Transaction.date).where(Transaction.fingerprint.like(f"{PREFIX}%")).distinct()
    )
    for acct, d in rows:
        out[acct].add(d)
    return out
