"""Parakh decision record: which layer decided each line, how sure, and why

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("transaction_id", sa.Integer, sa.ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("layer", sa.String(8), nullable=False),
        sa.Column("key", sa.String(40), nullable=False, server_default=""),
        sa.Column("txn_type", sa.String(30), nullable=False),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0"),
        sa.Column("why", sa.String(200), nullable=False, server_default=""),
        sa.Column("source_ref", sa.String(80), nullable=False, server_default=""),
        sa.Column("saved", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_decisions_transaction_id", "decisions", ["transaction_id"])


def downgrade():
    op.drop_index("ix_decisions_transaction_id", table_name="decisions")
    op.drop_table("decisions")
