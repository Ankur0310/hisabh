"""Series rules remember the taxonomy key of the answer (rent, not just "housing")

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("recurring_items") as b:
        b.add_column(sa.Column("key", sa.String(40), nullable=False, server_default=""))


def downgrade():
    with op.batch_alter_table("recurring_items") as b:
        b.drop_column("key")
