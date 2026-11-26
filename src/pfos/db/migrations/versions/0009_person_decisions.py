"""Phase 2: owner decisions about people (same / different / named)

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "person_decisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),  # same | different | named
        sa.Column("a", sa.String(120), nullable=False),
        sa.Column("b", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("kind", "a", "b", name="uq_person_decision"),
    )


def downgrade():
    op.drop_table("person_decisions")
