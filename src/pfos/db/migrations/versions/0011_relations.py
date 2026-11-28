"""Onboarding: who a payee is to the owner (family, friend, my own account, work)

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "relations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("counterparty_key", sa.String(60), nullable=False, unique=True),
        sa.Column("relation", sa.String(12), nullable=False),  # family | friend | me | work | other
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("relations")
