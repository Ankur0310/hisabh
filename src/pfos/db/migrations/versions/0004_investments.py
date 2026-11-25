"""M3: holdings snapshots and investment orders

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _ts():
    return [sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table(
        "holdings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=False, index=True),
        sa.Column("identifier", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("quantity", sa.String(40), nullable=False, server_default="0"),
        sa.Column("invested_paise", sa.Integer, nullable=False, server_default="0"),
        sa.Column("current_paise", sa.Integer),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("import_file_id", sa.Integer),
        *_ts(),
    )
    op.create_table(
        "investment_orders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=False, index=True),
        sa.Column("identifier", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("quantity", sa.String(40), nullable=False),
        sa.Column("price", sa.String(40), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("amount_minor", sa.Integer, nullable=False),
        sa.Column("fees_minor", sa.Integer, nullable=False, server_default="0"),
        sa.Column("order_ref", sa.String(80), nullable=False),
        sa.Column("executed_at", sa.Date, nullable=False),
        sa.Column("import_file_id", sa.Integer, index=True),
        *_ts(),
        sa.UniqueConstraint("account_id", "order_ref"),
    )
    op.add_column("import_files", sa.Column("extra_json", sa.Text, nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("import_files", "extra_json")
    op.drop_table("investment_orders")
    op.drop_table("holdings")
