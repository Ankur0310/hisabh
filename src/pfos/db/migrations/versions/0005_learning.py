"""M4: payee keys on transactions, learned rules, AI suggestions

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("transactions") as b:
        b.add_column(sa.Column("counterparty_key", sa.String(40)))
        b.add_column(sa.Column("counterparty_name", sa.String(80), nullable=False, server_default=""))
        b.add_column(sa.Column("counterparty_kind", sa.String(10), nullable=False, server_default=""))
        b.add_column(sa.Column("ai_suggestion", sa.String(80), nullable=False, server_default=""))
    op.create_index("ix_transactions_counterparty_key", "transactions", ["counterparty_key"])
    op.create_table(
        "rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("counterparty_key", sa.String(40), nullable=False, index=True),
        sa.Column("counterparty_name", sa.String(80), nullable=False, server_default=""),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("account_kind", sa.String(20), nullable=False, server_default=""),
        sa.Column("txn_type", sa.String(30), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id")),
        sa.Column("is_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("times_applied", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_applied_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("counterparty_key", "direction", "account_kind"),
    )


def downgrade():
    op.drop_table("rules")
    op.drop_index("ix_transactions_counterparty_key", "transactions")
    with op.batch_alter_table("transactions") as b:
        for c in ("ai_suggestion", "counterparty_kind", "counterparty_name", "counterparty_key"):
            b.drop_column(c)
