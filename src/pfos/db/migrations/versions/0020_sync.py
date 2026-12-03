"""Two-way sync between devices: a stable id (uid) and a "changed at" time (sync_at) on every table that holds
what you entered, plus what this device last agreed with the other one (sync_baseline) and what sync changed
(sync_log). Derived tables (the ledger) are not synced; they are rebuilt.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

# keep in step with pfos.sync.engine.TABLES (a migration must not import app code that changes later)
TABLES = (
    "accounts", "categories", "goals", "import_batches", "people", "person_decisions", "relations", "routing_rules",
    "share_answers", "tags", "waiting_answers", "budgets", "holdings", "import_files", "investment_orders",
    "ledger_accounts", "loan_events", "loans", "person_aliases", "recurring_items", "rules", "transactions",
    "decisions", "transaction_splits", "transaction_tags",
)  # fmt: skip


def upgrade():
    bind = op.get_bind()
    have = set(sa.inspect(bind).get_table_names())
    for t in TABLES:
        if t not in have:
            continue
        cols = {c["name"] for c in sa.inspect(bind).get_columns(t)}
        with op.batch_alter_table(t) as b:
            if "uid" not in cols:
                b.add_column(sa.Column("uid", sa.String(32), nullable=True))
            if "sync_at" not in cols:
                b.add_column(sa.Column("sync_at", sa.DateTime(timezone=True), nullable=True))
        stamp = "updated_at" if "updated_at" in cols else ("created_at" if "created_at" in cols else None)
        op.execute(f"UPDATE {t} SET uid = lower(hex(randomblob(16))) WHERE uid IS NULL")
        op.execute(f"UPDATE {t} SET sync_at = {stamp or 'CURRENT_TIMESTAMP'} WHERE sync_at IS NULL")
        op.create_index(f"ix_{t}_uid", t, ["uid"], unique=True)
    if "settings" in have:
        with op.batch_alter_table("settings") as b:
            b.add_column(sa.Column("sync_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "sync_baseline",
        sa.Column("peer", sa.String(40), primary_key=True),
        sa.Column("tbl", sa.String(40), primary_key=True),
        sa.Column("uid", sa.String(100), primary_key=True),
        sa.Column("hash", sa.String(40), nullable=False),
    )
    op.create_table(
        "sync_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("peer", sa.String(40), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("sync_log")
    op.drop_table("sync_baseline")
    for t in TABLES:
        op.drop_index(f"ix_{t}_uid", t)
        with op.batch_alter_table(t) as b:
            b.drop_column("sync_at")
            b.drop_column("uid")
    with op.batch_alter_table("settings") as b:
        b.drop_column("sync_at")
