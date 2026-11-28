"""Accounts in any currency (a Canadian or US bank account, a foreign card)

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("accounts") as b:
        b.add_column(sa.Column("currency", sa.String(3), nullable=False, server_default="INR"))


def downgrade():
    with op.batch_alter_table("accounts") as b:
        b.drop_column("currency")
