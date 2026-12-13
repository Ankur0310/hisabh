"""Two-way sync of what you entered, between this laptop and a phone (or any two hisabh copies).

What syncs: the tables in TABLES (accounts, statement rows, categories, your answers and rules, people, plans...)
and the settings in SETTINGS. What doesn't: the ledger (rebuilt from those after every sync), saved passwords,
the PIN, the AI cache, pairing and one-time-fix flags.

How it works
- Every synced row has a uid (the same on every device) and sync_at (when it last changed on this device).
- The phone keeps a baseline: the hash of every row as both sides had it after the last sync. To sync it sends,
  for every row, its baseline hash and its current hash (and the row itself where they differ).
- The laptop compares each row three ways (baseline, phone now, laptop now):
    changed on one side only  -> that side's row goes to the other
    changed on both, the same -> nothing to do
    changed on both, differs  -> the newer sync_at wins (a tie: the laptop), and the override is reported
    deleted on one side, unchanged on the other -> deleted on both
    deleted on one side, edited on the other     -> the edit wins (reported)
- A row new on the phone that matches a laptop row by its natural key (same category name and parent, same
  statement line fingerprint, same rule...) is the same row: it takes the laptop's uid, no duplicate.
- The laptop answers with the rows the phone must change; the phone applies them and saves the new baseline.
  If that answer is lost, the next sync finds both sides already equal where the laptop applied the phone's
  changes, so nothing is applied twice.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date, datetime, timezone
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

# Parents before children. Keep in step with migration 0020.
TABLES = (
    "accounts", "categories", "goals", "import_batches", "people", "person_decisions", "relations", "routing_rules",
    "share_answers", "tags", "waiting_answers", "budgets", "holdings", "import_files", "investment_orders",
    "ledger_accounts", "loan_events", "loans", "person_aliases", "recurring_items", "rules", "transactions",
    "decisions", "transaction_splits", "transaction_tags",
)  # fmt: skip

# Integer columns that point at another synced table without a declared foreign key.
SOFT_FKS = {
    ("transactions", "import_id"): "import_files",
    ("transactions", "series_id"): "recurring_items",
    ("holdings", "import_file_id"): "import_files",
    ("investment_orders", "import_file_id"): "import_files",
}

# How to recognise the same row made separately on two devices (first sync, default categories, a re-import).
NATURAL_KEYS: dict[str, tuple[str, ...]] = {
    "accounts": ("name",),
    "categories": ("name", "parent_id", "kind"),
    "people": ("key",),
    "person_decisions": ("kind", "a", "b"),
    "relations": ("counterparty_key",),
    "routing_rules": ("counterparty_key", "direction"),
    "share_answers": ("payment_fp", "bill_fp"),
    "tags": ("name",),
    "waiting_answers": ("line_fp",),
    "budgets": ("category_id",),
    "investment_orders": ("account_id", "order_ref"),
    "ledger_accounts": ("code",),
    "loans": ("account_id",),
    "person_aliases": ("kind", "value"),
    "rules": ("counterparty_key", "direction", "account_kind"),
    "transactions": ("account_id", "fingerprint"),
    "transaction_tags": ("transaction_id", "tag_id"),
    "holdings": ("account_id", "identifier"),
}

# Settings that are yours on every device. Everything else (PIN, vault, pairing, fix flags, AI model) is local.
SETTINGS = (
    "owner_name", "owner_full_name", "owner_facts", "financial_plan", "history_start", "small_spend_limit",
    "us_funding_handle", "usd_inr_rate", "fx_rates", "train_skipped", "fplan", "fplan_scores", "fplan_lives",
)  # fmt: skip

LABELS = {
    "transactions": "statement line",
    "categories": "category",
    "rules": "rule",
    "accounts": "account",
    "budgets": "budget",
    "goals": "goal",
    "people": "person",
    "recurring_items": "recurring item",
    "settings": "setting",
    "share_answers": "answer about a friend's payment",
    "waiting_answers": "answer about where money went",
    "person_decisions": "people answer",
    "transaction_splits": "split",
}

SKIP_COLS = {"id", "uid", "sync_at"}
NOT_HASHED = ("created_at", "updated_at")  # when a row was made or touched is not a difference in what it says


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_uid() -> str:
    return secrets.token_hex(16)


# ---------------------------------------------------------------------------- reading rows in a portable form


def _tables(s: Session) -> dict[str, sa.Table]:
    md = sa.MetaData()
    conn = s.connection()
    have = set(sa.inspect(conn).get_table_names())
    return {t: sa.Table(t, md, autoload_with=conn) for t in (*TABLES, "settings") if t in have}


def _fks(tables: dict[str, sa.Table]) -> dict[tuple[str, str], str]:
    out = dict(SOFT_FKS)
    for name, t in tables.items():
        for fk in t.foreign_keys:
            ref = fk.column.table.name
            if ref in tables and fk.column.name == "id":
                out[(name, fk.parent.name)] = ref
    return {k: v for k, v in out.items() if k[0] in tables and v in tables}


def _plain(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    return v


def _when(v: Any) -> str | None:
    """A change time, to the microsecond (two quick edits must still have an order)."""
    if isinstance(v, datetime):
        return v.replace(tzinfo=None).isoformat(timespec="microseconds")
    return None if v is None else str(v)


def _hash(data: dict[str, Any]) -> str:
    same = {k: v for k, v in data.items() if k not in NOT_HASHED}
    return hashlib.sha1(json.dumps(same, sort_keys=True, default=str).encode()).hexdigest()


def fill_uids(s: Session, tables: dict[str, sa.Table] | None = None) -> None:
    """Rows written outside the ORM (or before sync existed) get their uid now."""
    tables = tables or _tables(s)
    for name, t in tables.items():
        if name == "settings" or "uid" not in t.c:
            continue
        for (pk,) in s.execute(sa.select(t.c.id).where(t.c.uid.is_(None))).all() if "id" in t.c else []:
            s.execute(t.update().where(t.c.id == pk).values(uid=new_uid(), sync_at=now()))
        if "id" not in t.c:  # composite keys (transaction_tags)
            rows = s.execute(sa.select(*t.primary_key.columns).where(t.c.uid.is_(None))).all()
            for r in rows:
                cond = sa.and_(*(c == v for c, v in zip(t.primary_key.columns, r, strict=True)))
                s.execute(t.update().where(cond).values(uid=new_uid(), sync_at=now()))


def snapshot(s: Session) -> dict[str, dict[str, dict[str, Any]]]:
    """{table: {uid: {"h": hash, "at": sync_at, "d": row}}}, foreign keys written as the other row's uid."""
    tables = _tables(s)
    fill_uids(s, tables)
    fks = _fks(tables)
    uid_of: dict[str, dict[Any, str]] = {}
    for name, t in tables.items():
        if name != "settings" and "id" in t.c:
            uid_of[name] = dict(s.execute(sa.select(t.c.id, t.c.uid)).tuples().all())
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for name, t in tables.items():
        rows: dict[str, dict[str, Any]] = {}
        if name == "settings":
            for r in s.execute(sa.select(t).where(t.c.key.in_(SETTINGS))).mappings():
                sd = {"key": r["key"], "value": r["value"]}
                rows[r["key"]] = {"h": _hash(sd), "at": _when(r.get("sync_at")), "d": sd}
            out[name] = rows
            continue
        for r in s.execute(sa.select(t)).mappings():
            d: dict[str, Any] = {}
            for c in t.columns:
                if c.name in SKIP_COLS:
                    continue
                v = r[c.name]
                ref = fks.get((name, c.name))
                if ref is not None and v is not None:
                    v = uid_of.get(ref, {}).get(v)  # a dangling pointer becomes None
                d[c.name] = _plain(v)
            rows[r["uid"]] = {"h": _hash(d), "at": _when(r["sync_at"]), "d": d}
        out[name] = rows
    return out


# ---------------------------------------------------------------------------- writing rows


def _value(col: sa.Column, v: Any) -> Any:
    if v is None:
        return None
    t = col.type
    try:
        if isinstance(t, sa.DateTime):
            return datetime.fromisoformat(v)
        if isinstance(t, sa.Date):
            return date.fromisoformat(v)
        if isinstance(t, sa.LargeBinary):
            return bytes.fromhex(v)
        if isinstance(t, sa.Boolean):
            return bool(v)
    except (TypeError, ValueError):
        return v
    return v


class Writer:
    """Applies portable rows to this device's database, turning uids back into local ids."""

    def __init__(self, s: Session):
        self.s = s
        self.tables = _tables(s)
        self.fks = _fks(self.tables)
        self.ids: dict[str, dict[str, Any]] = {}
        self.alias: dict[str, dict[str, str]] = {}  # the other device's uid -> this device's, for rows joined by key
        for name, t in self.tables.items():
            if name != "settings" and "id" in t.c:
                self.ids[name] = {u: i for i, u in self.s.execute(sa.select(t.c.id, t.c.uid)).tuples().all()}

    def local_id(self, table: str, uid: str | None) -> Any:
        if uid is None:
            return None
        uid = self.alias.get(table, {}).get(uid, uid)
        return self.ids.get(table, {}).get(uid)

    def _values(self, table: str, data: dict[str, Any], skip_self: bool = False) -> dict[str, Any]:
        t = self.tables[table]
        out: dict[str, Any] = {}
        for k, v in data.items():
            if k not in t.c or k in SKIP_COLS:
                continue
            ref = self.fks.get((table, k))
            if ref is not None:
                if skip_self and ref == table:
                    continue
                v = self.local_id(ref, v)
            out[k] = _value(t.c[k], v)
        return out

    def find_natural(self, table: str, data: dict[str, Any]) -> str | None:
        """The uid of a row here that is the same thing as `data` by its natural key, if any."""
        keys = NATURAL_KEYS.get(table)
        t = self.tables.get(table)
        if not keys or t is None or not all(k in t.c for k in keys):
            return None
        vals = self._values(table, {k: data.get(k) for k in keys})
        if any(k not in vals for k in keys) or all(vals[k] is None for k in keys):
            return None
        cond = sa.and_(*((t.c[k].is_(None) if vals[k] is None else t.c[k] == vals[k]) for k in keys))
        row = self.s.execute(sa.select(t.c.uid).where(cond).limit(1)).first()
        return row[0] if row else None

    def rekey(self, table: str, old: str, new: str) -> None:
        t = self.tables[table]
        self.s.execute(t.update().where(t.c.uid == old).values(uid=new))
        if table in self.ids and old in self.ids[table]:
            self.ids[table][new] = self.ids[table].pop(old)

    def put(self, table: str, uid: str, data: dict[str, Any], at: str | None) -> None:
        t = self.tables[table]
        stamp = datetime.fromisoformat(at) if at else now()
        if table == "settings":
            exists = self.s.execute(sa.select(t.c.key).where(t.c.key == uid)).first()
            vals = {"value": data["value"], "sync_at": stamp}
            if exists:
                self.s.execute(t.update().where(t.c.key == uid).values(**vals))
            else:
                self.s.execute(t.insert().values(key=uid, **vals))
            return
        vals = self._values(table, data, skip_self=True)
        vals["sync_at"] = stamp
        lid = self.local_id(table, uid)
        if lid is not None or ("id" not in t.c and self.s.execute(sa.select(t.c.uid).where(t.c.uid == uid)).first()):
            self.s.execute(t.update().where(t.c.uid == uid).values(**vals))
        else:
            res = self.s.execute(t.insert().values(uid=uid, **vals))
            if "id" in t.c:
                self.ids.setdefault(table, {})[uid] = res.inserted_primary_key[0]  # type: ignore[attr-defined]

    def put_self_refs(self, table: str, uid: str, data: dict[str, Any]) -> None:
        """Second pass: columns that point at the same table (category parent, merged person)."""
        t = self.tables[table]
        vals = {}
        for k, v in data.items():
            if self.fks.get((table, k)) == table:
                vals[k] = self.local_id(table, v)
        if vals:
            self.s.execute(t.update().where(t.c.uid == uid).values(**vals))

    def delete(self, table: str, uid: str) -> None:
        t = self.tables[table]
        col = t.c.key if table == "settings" else t.c.uid
        self.s.execute(t.delete().where(col == uid))


# ---------------------------------------------------------------------------- the two sides of one sync


def baseline(s: Session, peer: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for tbl, uid, h in s.execute(sa.text("SELECT tbl, uid, hash FROM sync_baseline WHERE peer = :p"), {"p": peer}):
        out.setdefault(tbl, {})[uid] = h
    return out


def save_baseline(s: Session, peer: str, snap: dict[str, dict[str, dict[str, Any]]]) -> None:
    s.execute(sa.text("DELETE FROM sync_baseline WHERE peer = :p"), {"p": peer})
    rows = [{"p": peer, "t": tbl, "u": uid, "h": r["h"]} for tbl, rs in snap.items() for uid, r in rs.items()]
    if rows:
        s.execute(sa.text("INSERT INTO sync_baseline (peer, tbl, uid, hash) VALUES (:p, :t, :u, :h)"), rows)


def request(s: Session, peer: str = "laptop") -> dict[str, Any]:
    """The phone's side, step 1: for every row, its baseline hash and its hash now (and the row where changed)."""
    snap = snapshot(s)
    base = baseline(s, peer)
    rows: dict[str, dict[str, list[Any]]] = {}
    for tbl in (*TABLES, "settings"):
        now_rows, was = snap.get(tbl, {}), base.get(tbl, {})
        out: dict[str, list[Any]] = {}
        for uid in set(now_rows) | set(was):
            cur = now_rows.get(uid)
            b = was.get(uid)
            h = cur["h"] if cur else None
            out[uid] = [b, h, cur["at"] if cur else None, cur["d"] if cur and h != b else None]
        rows[tbl] = out
    return {"v": 1, "rows": rows, "first": not base}


def _describe(tbl: str, d: dict[str, Any] | None) -> str:
    if not d:
        return LABELS.get(tbl, tbl.replace("_", " "))
    for k in ("name", "counterparty_name", "description", "raw_narration", "code", "key", "line_fp", "payment_fp"):
        if d.get(k):
            text = str(d[k])[:60]
            if tbl == "transactions" and d.get("date"):
                text = f"{d['date']} {text}"
            return f"{LABELS.get(tbl, tbl.replace('_', ' '))} “{text}”"
    return LABELS.get(tbl, tbl.replace("_", " "))


def merge(s: Session, req: dict[str, Any], me: str = "laptop", them: str = "phone") -> dict[str, Any]:
    """The laptop's side: apply what the phone changed, answer with what the phone must change, report overrides."""
    mine = snapshot(s)
    w = Writer(s)
    report: list[dict[str, Any]] = []
    rekeys: dict[str, dict[str, str]] = {}
    seconds: list[tuple[str, str, dict[str, Any]]] = []
    deletes: list[tuple[str, str]] = []
    for tbl in (*TABLES, "settings"):
        if tbl not in w.tables:
            continue
        theirs: dict[str, list[Any]] = dict(req.get("rows", {}).get(tbl, {}))
        here = mine.get(tbl, {})
        # a row new on the phone that is the same thing as a row here: take this device's uid. Repeated so that
        # rows pointing at a parent in the same table (a sub-category) match once their parent has matched.
        for _ in range(6):
            matched = False
            for uid, (b, h, _at, d) in list(theirs.items()):
                if b is None and h is not None and uid not in here and d is not None and tbl != "settings":
                    if uid in w.alias.get(tbl, {}):
                        continue
                    if any(
                        w.fks.get((tbl, k)) == tbl and v is not None and w.local_id(tbl, v) is None
                        for k, v in d.items()
                    ):
                        continue  # its parent hasn't matched yet: next round
                    same = w.find_natural(tbl, d)
                    if same and same not in theirs:
                        rekeys.setdefault(tbl, {})[uid] = same
                        w.alias.setdefault(tbl, {})[uid] = same  # later rows pointing at the phone's uid find it
                        theirs[same] = theirs.pop(uid)
                        matched = True
            if not matched:
                break
        # rows that point at a joined row now carry this device's uid, so compare them as they will be stored
        for uid, (b, _h, at, d) in list(theirs.items()):
            if d is not None and w.alias:
                d2 = {k: (w.alias.get(w.fks[(tbl, k)], {}).get(v, v) if (tbl, k) in w.fks else v) for k, v in d.items()}
                if d2 != d:
                    theirs[uid] = [b, _hash(d2), at, d2]
        for uid, (b, h, at, d) in theirs.items():
            cur = here.get(uid)
            mh = cur["h"] if cur else None
            they_changed, i_changed = h != b, mh != b
            if not they_changed or h == mh:
                continue
            if not i_changed:  # only the phone changed it
                if h is None:
                    deletes.append((tbl, uid))
                else:
                    w.put(tbl, uid, d, at)
                    seconds.append((tbl, uid, d))
                continue
            # both changed, differently
            if h is None:  # deleted there, edited here: the edit stays
                report.append(
                    {
                        "what": _describe(tbl, cur["d"] if cur else None),
                        "kept": me,
                        "why": f"deleted on {them}, changed on {me}",
                    }
                )
                continue
            if mh is None:  # deleted here, edited there: the edit comes back
                w.put(tbl, uid, d, at)
                seconds.append((tbl, uid, d))
                report.append({"what": _describe(tbl, d), "kept": them, "why": f"deleted on {me}, changed on {them}"})
                continue
            theirs_at, mine_at = at or "", (cur or {}).get("at") or ""
            if b is None and req.get("first"):  # a new phone joining: the laptop's version of everything
                continue  # (the name typed while setting the phone up must not replace the laptop's)
            if theirs_at > mine_at:
                w.put(tbl, uid, d, at)
                seconds.append((tbl, uid, d))
                report.append({"what": _describe(tbl, d), "kept": them, "why": f"changed on both; {them} was newer"})
            else:
                report.append(
                    {
                        "what": _describe(tbl, cur["d"] if cur else None),
                        "kept": me,
                        "why": f"changed on both; {me} was newer",
                    }
                )
    for tbl, uid, d in seconds:
        w.put_self_refs(tbl, uid, d)
    for tbl, uid in reversed(deletes):
        w.delete(tbl, uid)
    s.flush()
    final = snapshot(s)
    # what the phone must do to end up equal to this device
    out_rows: dict[str, dict[str, Any]] = {}
    out_del: dict[str, list[str]] = {}
    for tbl in (*TABLES, "settings"):
        theirs = dict(req.get("rows", {}).get(tbl, {}))
        for old, new in rekeys.get(tbl, {}).items():
            theirs[new] = theirs.pop(old)
        here = final.get(tbl, {})
        for uid, r in here.items():
            t = theirs.get(uid)
            if t is None or t[1] != r["h"]:
                out_rows.setdefault(tbl, {})[uid] = {"at": r["at"], "d": r["d"]}
        for uid, t in theirs.items():
            if t[1] is not None and uid not in here:
                out_del.setdefault(tbl, []).append(uid)
    log(s, them, report, sent=sum(len(v) for v in out_rows.values()), got=len(seconds) + len(deletes))
    return {"v": 1, "rows": out_rows, "deleted": out_del, "rekey": rekeys, "report": report}


def apply(s: Session, resp: dict[str, Any], peer: str = "laptop") -> dict[str, Any]:
    """The phone's side, step 2: take the laptop's answer, then remember this state as the new baseline."""
    w = Writer(s)
    for tbl, pairs in resp.get("rekey", {}).items():
        for old, new in pairs.items():
            if tbl in w.tables:
                w.rekey(tbl, old, new)
    rows = resp.get("rows", {})
    for tbl in (*TABLES, "settings"):
        for uid, r in rows.get(tbl, {}).items():
            if tbl in w.tables:
                w.put(tbl, uid, r["d"], r["at"])
    for tbl in TABLES:
        for uid, r in rows.get(tbl, {}).items():
            if tbl in w.tables:
                w.put_self_refs(tbl, uid, r["d"])
    for tbl in reversed((*TABLES, "settings")):
        for uid in resp.get("deleted", {}).get(tbl, []):
            if tbl in w.tables:
                w.delete(tbl, uid)
    s.flush()
    save_baseline(s, peer, snapshot(s))
    report = list(resp.get("report", []))
    log(s, peer, report, sent=0, got=sum(len(v) for v in rows.values()))
    return {
        "changed": sum(len(v) for v in rows.values()) + sum(len(v) for v in resp.get("deleted", {}).values()),
        "report": report,
    }


def log(s: Session, peer: str, report: list[dict[str, Any]], sent: int, got: int) -> None:
    s.execute(
        sa.text("INSERT INTO sync_log (at, peer, summary) VALUES (:a, :p, :s)"),
        {"a": now(), "p": peer, "s": json.dumps({"report": report, "sent": sent, "got": got})},
    )


def recent(s: Session, n: int = 5) -> list[dict[str, Any]]:
    out = []
    for at, peer, summary in s.execute(
        sa.text("SELECT at, peer, summary FROM sync_log ORDER BY id DESC LIMIT :n"), {"n": n}
    ):
        d = json.loads(summary)
        d.update(at=at, peer=peer)
        out.append(d)
    return out


# ---------------------------------------------------------------------------- stamping ORM writes


def stamp_writes(session: Session, flush_context: Any) -> None:
    """after_flush: rows the app just added or changed get a uid (if new) and sync_at = now."""
    by_table: dict[str, list[Any]] = {}
    keys: list[str] = []
    for obj in list(session.new) + list(session.dirty):
        table = getattr(obj, "__tablename__", None)
        if table == "settings" and getattr(obj, "key", None) in SETTINGS:
            keys.append(obj.key)
        if table in TABLES and hasattr(obj, "id") and getattr(obj, "id", None) is not None:
            by_table.setdefault(table, []).append(obj.id)
    if not by_table and not keys:
        return
    conn = session.connection()
    if keys and _has_sync_cols(conn, "settings"):
        st = sa.table("settings", sa.column("key"), sa.column("sync_at"))
        conn.execute(st.update().where(st.c.key.in_(keys)).values(sync_at=now()))
    for table, ids in by_table.items():
        if not _has_sync_cols(conn, table):
            continue
        t = sa.table(table, sa.column("id"), sa.column("uid"), sa.column("sync_at"))
        conn.execute(t.update().where(t.c.id.in_(ids)).values(sync_at=now()))
        for (i,) in conn.execute(sa.select(t.c.id).where(t.c.id.in_(ids), t.c.uid.is_(None))).all():
            conn.execute(t.update().where(t.c.id == i).values(uid=new_uid()))


_cols_seen: dict[tuple[str, str], bool] = {}


def _has_sync_cols(conn: Any, table: str) -> bool:
    key = (str(conn.engine.url), table)
    if key not in _cols_seen:
        _cols_seen[key] = "sync_at" in {c["name"] for c in sa.inspect(conn).get_columns(table)}
    return _cols_seen[key]
