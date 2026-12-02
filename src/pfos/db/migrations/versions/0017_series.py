"""Series (Parakh L5): lines link to the series they belong to; a series answered in the Inbox is a rule

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("recurring_items") as b:
        b.add_column(sa.Column("source", sa.String(10), nullable=False, server_default="plan"))
    op.add_column("transactions", sa.Column("series_id", sa.Integer, nullable=True))
    op.create_index("ix_transactions_series_id", "transactions", ["series_id"])


def downgrade():
    op.drop_index("ix_transactions_series_id", "transactions")
    with op.batch_alter_table("transactions") as b:
        b.drop_column("series_id")
    with op.batch_alter_table("recurring_items") as b:
        b.drop_column("source")
