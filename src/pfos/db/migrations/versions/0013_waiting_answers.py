"""One-off answers for waiting rows, kept outside the ledger so a rebuild can replay them; the ledger's
links back to statement rows, accounts and categories no longer block deleting those (SET NULL), so an
import can be undone after the ledger is built

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


NC = {"fk": "fk_%(table_name)s_%(column_0_name)s"}
LINKS = {
    "statement_lines": [("legacy_transaction_id", "transactions"), ("import_file_id", "import_files")],
    "ledger_accounts": [("legacy_account_id", "accounts"), ("legacy_category_id", "categories")],
}


def _relink(ondelete):
    # SQLite checks every view when a table is renamed, so views over these tables (the ledger preview
    # adds some) are set aside and put back exactly as they were. A half-finished earlier attempt can
    # leave a work table behind; it is cleared first.
    bind = op.get_bind()
    views = bind.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type = 'view'").fetchall()
    for name, _ in views:
        op.execute(f'DROP VIEW IF EXISTS "{name}"')
    for table, cols in LINKS.items():
        op.execute(f'DROP TABLE IF EXISTS "_alembic_tmp_{table}"')
        with op.batch_alter_table(table, naming_convention=NC, recreate="always") as b:
            for col, ref in cols:
                name = f"fk_{table}_{col}"
                b.drop_constraint(name, type_="foreignkey")
                b.create_foreign_key(name, ref, [col], ["id"], ondelete=ondelete)
    for _, sql in views:
        op.execute(sql)


def upgrade():
    _relink("SET NULL")
    op.create_table(
        "waiting_answers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("line_fp", sa.String(64), nullable=False, unique=True),  # statement-line fingerprint of the row
        sa.Column("target_code", sa.String(200), nullable=False),  # a ledger account, or "transfer:<code>"
        sa.Column("label", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("waiting_answers")
    _relink(None)
