"""Build a ledger preview database from a COPY of the V0 database. The source is opened read-only.

    python tools/dev/build_ledger_preview.py <v0 finance.db> <output folder>

Writes <output folder>/finance.db: all V0 tables (unchanged copy) + the ledger tables filled by the
converter + read-only views for browsing. Prints counts and the balance check only, no amounts.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

VIEWS = {
    "v_accounts": """
        select la.code, la.name, la.type, la.currency, p.code as parent
        from ledger_accounts la left join ledger_accounts p on p.id = la.parent_id order by la.code""",
    "v_balances": """
        select la.code, la.type,
               printf('%.2f', sum(po.amount_paise) * (case when la.type in ('asset','expense') then 1 else -1 end) / 100.0) as balance_rupees,
               count(*) as postings
        from postings po join ledger_accounts la on la.id = po.account_id
        group by la.code having sum(po.amount_paise) <> 0 order by la.code""",
    "v_entry_lines": """
        select e.id as entry_id, e.date, e.description, e.source, la.code as account,
               printf('%.2f', po.amount_paise / 100.0) as amount_rupees, po.status, po.statement_line_id
        from entries e join postings po on po.entry_id = e.id join ledger_accounts la on la.id = po.account_id
        order by e.date, e.id, po.id""",
    "v_monthly_spend": """
        select strftime('%Y-%m', e.date) as month, la.code as category,
               printf('%.2f', sum(po.amount_paise) / 100.0) as spent_rupees
        from postings po join entries e on e.id = po.entry_id join ledger_accounts la on la.id = po.account_id
        where la.type = 'expense' group by month, la.code order by month, sum(po.amount_paise) desc""",
    "v_people_owe_me": """
        select substr(la.code, 19) as person, printf('%.2f', sum(po.amount_paise) / 100.0) as owes_me_rupees
        from postings po join ledger_accounts la on la.id = po.account_id
        where la.code like 'Assets:Receivable:%' group by la.code having sum(po.amount_paise) <> 0 order by 2 desc""",
    "v_unmatched": """
        select e.date, e.description, la2.code as account, printf('%.2f', p1.amount_paise / 100.0) as amount_rupees,
               la.code as waiting_in, trim(substr(p2.memo, instr(p2.memo, '|') + 1)) as reason
        from postings p1 join entries e on e.id = p1.entry_id
        join postings p2 on p2.entry_id = e.id and p2.id <> p1.id
        join ledger_accounts la on la.id = p2.account_id and la.code like 'Assets:Clearing:%'
        join ledger_accounts la2 on la2.id = p1.account_id order by reason, e.date""",
    "v_routed": """
        select trim(substr(p.memo, instr(p.memo, '|') + 1)) as reason, la.code as routed_to, count(*) as rows,
               printf('%.2f', sum(p.amount_paise) / 100.0) as net_rupees
        from postings p join ledger_accounts la on la.id = p.account_id
        where instr(p.memo, '|') > 0 group by reason, la.code order by rows desc""",
}


def main(src: str, out_dir: str) -> None:
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp())
    db = work / "finance.db"
    # Every connection is closed explicitly: an open one keeps the file locked (e.g. for journal_mode below).
    with (
        closing(sqlite3.connect(f"file:{Path(src).expanduser()}?mode=ro", uri=True)) as s,
        closing(sqlite3.connect(db)) as d,
    ):
        s.backup(d)

    os.environ["PFOS_DATA_DIR"] = str(work)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from pfos.db.migrate import upgrade_to_latest
    from pfos.db.session import reset_engine, session_scope
    from pfos.legacy import v0
    from pfos.store import ledger as store

    upgrade_to_latest()
    kept = 0
    old_preview = out / "finance.db"
    if old_preview.exists():  # carry the owner's answers (routing rules) over to the rebuilt copy
        with closing(sqlite3.connect(f"file:{old_preview}?mode=ro", uri=True)) as o, closing(sqlite3.connect(db)) as d:
            if o.execute("select 1 from sqlite_master where name = 'routing_rules'").fetchone():
                rules = o.execute(
                    "select counterparty_key, direction, target_code, label, created_at from routing_rules"
                ).fetchall()
                d.executemany(
                    "insert or replace into routing_rules (counterparty_key, direction, target_code, label, created_at) values (?, ?, ?, ?, ?)",
                    rules,
                )
                d.commit()
                kept = len(rules)
    with session_scope() as s:
        rep = v0.convert(s)
    with session_scope() as s:
        par = v0.parity(s)
        bad = store.unbalanced_entries(s)
        total, once = v0.legacy_rows_converted(s)
        cells, cells_ok = v0.category_parity(s)
    reset_engine()

    with closing(sqlite3.connect(db)) as c:
        for name, sql in VIEWS.items():
            c.execute(f"drop view if exists {name}")
            c.execute(f"create view {name} as {sql}")
        c.commit()
        c.execute("pragma wal_checkpoint(truncate)")
        c.execute("pragma journal_mode=delete")
    target = out / "finance.db"
    for leftover in ("finance.db-wal", "finance.db-shm"):
        (out / leftover).unlink(missing_ok=True)
    shutil.copyfile(db, target)
    # The app runs SQLite in WAL mode (as in project_1). Store the copy that way, so the app never has to
    # switch modes while starting up (on macOS that switch collided with the start-up jobs: "database is locked").
    with closing(sqlite3.connect(target)) as c:
        c.execute("pragma journal_mode=wal")
    shutil.rmtree(work, ignore_errors=True)

    print(f"written: {target} (answers carried over: {kept})")
    print(
        f"entries {rep.entries} | statement lines {rep.statement_lines} | transfer pairs {rep.transfer_pairs} "
        f"| expected postings {rep.expected_postings} | rows waiting in clearing {rep.clearing_rows}"
    )
    print("rows whose other side was unknown, routed:", dict(sorted(rep.by_route.items(), key=lambda kv: -kv[1])))
    print(f"V0 rows converted exactly once: {once} of {total} | unbalanced entries: {len(bad)}")
    print(f"balances matching V0: {sum(p.ok for p in par)} of {len(par)}")
    print(f"category x month totals matching V0: {cells_ok} of {cells}")
    for p in par:
        if not p.ok:
            print(f"  MISMATCH {p.account}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
