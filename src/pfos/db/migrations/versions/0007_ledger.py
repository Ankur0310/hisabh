"""Phase 1: double-entry ledger tables

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "people",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("key", sa.String(60), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("merged_into_id", sa.Integer, sa.ForeignKey("people.id")),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "ledger_accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(200), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("ledger_accounts.id")),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("people.id")),
        sa.Column("legacy_account_id", sa.Integer, sa.ForeignKey("accounts.id")),
        sa.Column("legacy_category_id", sa.Integer, sa.ForeignKey("categories.id")),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("type in ('asset','liability','income','expense','equity')", name="ck_ledger_account_type"),
    )
    op.create_table(
        "entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("reverses_id", sa.Integer, sa.ForeignKey("entries.id")),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "statement_lines",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("import_file_id", sa.Integer, sa.ForeignKey("import_files.id")),
        sa.Column("ledger_account_id", sa.Integer, sa.ForeignKey("ledger_accounts.id"), nullable=False),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("raw_text", sa.Text, nullable=False, server_default=""),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("legacy_transaction_id", sa.Integer, sa.ForeignKey("transactions.id")),
        sa.UniqueConstraint("ledger_account_id", "fingerprint", name="uq_statement_line_fp"),
        sa.CheckConstraint("amount_paise > 0", name="ck_statement_line_positive"),
        sa.CheckConstraint("direction in ('in','out')", name="ck_statement_line_direction"),
    )
    op.create_table(
        "postings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entry_id", sa.Integer, sa.ForeignKey("entries.id"), nullable=False, index=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("ledger_accounts.id"), nullable=False, index=True),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="confirmed"),
        sa.Column("statement_line_id", sa.Integer, sa.ForeignKey("statement_lines.id"), unique=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("foreign_amount_minor", sa.Integer),
        sa.Column("fx_rate_micro", sa.Integer),
        sa.Column("memo", sa.Text, nullable=False, server_default=""),
        sa.CheckConstraint("amount_paise <> 0", name="ck_posting_nonzero"),
        sa.CheckConstraint("status in ('confirmed','expected')", name="ck_posting_status"),
    )
    op.create_table(
        "person_aliases",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("people.id"), nullable=False, index=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("value", sa.String(120), nullable=False),
        sa.Column("confirmed", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("kind", "value", name="uq_alias"),
    )
    op.create_table(
        "splits",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entry_id", sa.Integer, sa.ForeignKey("entries.id"), nullable=False, unique=True),
        sa.Column("method", sa.String(10), nullable=False),
    )
    op.create_table(
        "split_shares",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("split_id", sa.Integer, sa.ForeignKey("splits.id"), nullable=False, index=True),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("people.id")),
        sa.Column("amount_paise", sa.Integer, nullable=False),
    )
    op.create_table(
        "obligations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("person_id", sa.Integer, sa.ForeignKey("people.id"), nullable=False, index=True),
        sa.Column("direction", sa.String(12), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("opened_on", sa.Date, nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("split_share_id", sa.Integer, sa.ForeignKey("split_shares.id")),
        sa.Column("source_entry_id", sa.Integer, sa.ForeignKey("entries.id")),
        sa.Column("written_off_reason", sa.Text, nullable=False, server_default=""),
        sa.CheckConstraint("amount_paise > 0", name="ck_obligation_positive"),
    )
    op.create_table(
        "settlements",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("obligation_id", sa.Integer, sa.ForeignKey("obligations.id"), nullable=False, index=True),
        sa.Column("entry_id", sa.Integer, sa.ForeignKey("entries.id"), nullable=False),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.CheckConstraint("amount_paise > 0", name="ck_settlement_positive"),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("type", sa.String(30), nullable=False, index=True),
        sa.Column("subject", sa.String(60), nullable=False, index=True),
        sa.Column("details_json", sa.Text, nullable=False, server_default="{}"),
    )
    # Append-only history: the database itself refuses edits and deletes of events.
    op.execute(
        "CREATE TRIGGER events_no_update BEFORE UPDATE ON events "
        "BEGIN SELECT RAISE(ABORT, 'events are append-only'); END"
    )
    op.execute(
        "CREATE TRIGGER events_no_delete BEFORE DELETE ON events "
        "BEGIN SELECT RAISE(ABORT, 'events are append-only'); END"
    )


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS events_no_update")
    op.execute("DROP TRIGGER IF EXISTS events_no_delete")
    for t in (
        "events",
        "settlements",
        "obligations",
        "split_shares",
        "splits",
        "person_aliases",
        "postings",
        "statement_lines",
        "entries",
        "ledger_accounts",
        "people",
    ):
        op.drop_table(t)
