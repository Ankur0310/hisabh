"""Phase 2: owner answers about money from friends that matches no loan (bill shares)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "share_answers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("payment_fp", sa.String(64), nullable=False),  # statement-line fingerprint of the friend's payment
        sa.Column("kind", sa.String(16), nullable=False),  # share | before_history | income
        sa.Column(
            "bill_fp", sa.String(64), nullable=False, server_default=""
        ),  # statement-line fingerprint of the bill
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("payment_fp", "bill_fp", name="uq_share_answer"),
    )


def downgrade():
    op.drop_table("share_answers")
