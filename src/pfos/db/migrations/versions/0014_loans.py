"""Loans the owner is repaying: terms, rate changes and the lender's balance on a date

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "loans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, unique=True
        ),
        sa.Column("ref_digits", sa.String(20), nullable=False, server_default=""),  # last digits of the loan number
        sa.Column("rate_bp", sa.Integer, nullable=False, server_default="0"),  # % a year x 100 (9.25% = 925)
        sa.Column("emi_paise", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "loan_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("on_date", sa.Date, nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),  # rate | balance
        sa.Column("value", sa.Integer, nullable=False),  # rate_bp, or the outstanding the lender showed (paise)
        sa.Column("created_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_loan_events_account", "loan_events", ["account_id"])


def downgrade():
    op.drop_index("ix_loan_events_account", table_name="loan_events")
    op.drop_table("loan_events")
    op.drop_table("loans")
