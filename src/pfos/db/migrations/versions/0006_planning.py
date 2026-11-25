"""M6: recurring items, budgets, goals

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _ts():
    return [sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table(
        "recurring_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("counterparty_key", sa.String(40), nullable=False, server_default="", index=True),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id")),
        sa.Column("txn_type", sa.String(30), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id")),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("tolerance_pct", sa.Integer, nullable=False, server_default="15"),
        sa.Column("frequency", sa.String(10), nullable=False, server_default="monthly"),
        sa.Column("day", sa.Integer, nullable=False, server_default="1"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        *_ts(),
    )
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id"), unique=True),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        *_ts(),
    )
    op.create_table(
        "goals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("target_paise", sa.Integer, nullable=False),
        sa.Column("target_date", sa.Date),
        sa.Column("account_ids", sa.String(200), nullable=False, server_default=""),
        sa.Column("manual_paise", sa.Integer, nullable=False, server_default="0"),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        *_ts(),
    )


def downgrade():
    for t in ("goals", "budgets", "recurring_items"):
        op.drop_table(t)
