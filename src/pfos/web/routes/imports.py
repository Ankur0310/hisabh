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
from pfos.importers.base import ParsedRow
from pfos.match import failed
from pfos.services import accounts as acct_svc
from pfos.services import imports as svc
from pfos.services import onboarding
from pfos.web.templating import templates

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


@router.get("")
def landing(request: Request, msg: str = ""):
    with session_scope() as s:
        batches = list(s.scalars(select(ImportBatch).order_by(ImportBatch.id.desc()).limit(30)))
        accts = acct_svc.list_accounts(s)
        cov = svc.coverage(s)
        history = [(b, json.loads(b.summary_json or "{}"), len(b.files)) for b in batches]
        kept = [(f, f.account.name) for f in svc.kept_files(s)]
        grid_months, grid = _coverage_grid(accts, cov)
        return templates.TemplateResponse(
            request,
            "imports/landing.html",
            {
                "active": "/import",
                "history": history,
                "accounts": accts,
                "cov": cov,
                "msg": msg,
                "modes": MODES,
                "kept": kept,
                "grid_months": grid_months,
                "grid": grid,
            },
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
    """Where the batch page lives: inside onboarding for a new person's first import."""
    return "/welcome/statements" if mode == "initial" and onboarding.active() else f"/import/{mode}"


@router.get("/{mode}")
def batch_page(request: Request, mode: str, msg: str = "", error: str = ""):
    if mode not in MODES:
        return RedirectResponse("/import", status_code=303)
    with session_scope() as s:
        if not acct_svc.list_accounts(s):
            return _go("/accounts", "Add your accounts first")
        ctx = batch_context(s, mode)
        return templates.TemplateResponse(
            request, "imports/batch.html", {"active": "/import", "msg": msg, "error": error, **ctx}
        )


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
    from pfos.services import investments as inv_svc
    from pfos.services import transfers as tr_svc

    with session_scope() as s:
        linked = tr_svc.auto_link(s)["linked"]
        inv_svc.sync_us(s)
        inv_svc.sync_platform_money(s)
        inv_svc.sync_booked_gains(s)
        inv_svc.sync_us_value(s)
        tr_svc.sync_card_payments(s)
        failed_n = failed.auto_mark(s)
    from pfos.tagging import engine

    started = engine.pending_groups() > 0 and engine.start_background()
    if mode == "initial" and onboarding.active():
        onboarding.reach("read")
        return _go("/welcome/read", f"Imported {r['added']} transactions.")
    return _go(
        "/review" if started else "/import",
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


@router.get("/file/{file_id}")
def file_detail(request: Request, file_id: int):
    with session_scope() as s:
        f = s.get(ImportFile, file_id)
        if not f:
            return RedirectResponse("/import", status_code=303)
        aliases = svc._aliases()
        rows = [ParsedRow.from_json(r) for r in json.loads(f.rows_json or "[]")]
        from pfos.tagging import learned as _l

        rmap = _l.rules_map(s)
        preview = [(r, svc._classify_row(r, f.account, aliases, rmap)) for r in rows]
        extra = json.loads(f.extra_json or "{}")
        return templates.TemplateResponse(
            request,
            "imports/file.html",
            {
                "active": "/import",
                "f": f,
                "rows": preview,
                "errors": json.loads(f.errors_json or "[]"),
                "warnings": json.loads(f.warnings_json or "[]"),
                "extra": extra,
                "liability": f.account.kind == "credit_card",
            },
        )


def _coverage_grid(accts, cov, n: int = 12):
    """Last n months x accounts: 'in' (a statement covers part of the month), 'gap' (missing after the
    account's first statement), 'none' (before it)."""
    t = date.today()
    months = []
    y, m = t.year, t.month
    for _ in range(n):
        months.insert(0, (y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    rows = []
    for a in accts:
        c = cov.get(a.id)
        cells = []
        for y, m in months:
            first = date(y, m, 1)
            last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
            label = f"{a.name}, {first.strftime('%B %Y')}"
            if not c or last < c["from"]:
                cells.append(("none", label + ": before the first statement"))
            elif any(f <= last and t2 >= first for f, t2 in c["ranges"]):
                cells.append(("in", label + ": statement read"))
            elif first > t:
                cells.append(("none", label))
            else:
                cells.append(("gap", label + ": missing"))
        rows.append((a.name, cells))
    return [date(y, m, 1) for y, m in months], rows
