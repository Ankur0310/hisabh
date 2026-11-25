"""M1: accounts, categories, transactions, splits, tags + default categories

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-22
"""

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _ts():
    return [sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("institution", sa.String(100), nullable=False, server_default=""),
        sa.Column("source_parser", sa.String(50), nullable=False, server_default=""),
        sa.Column("last4", sa.String(4), nullable=False, server_default=""),
        sa.Column("opening_balance_paise", sa.Integer, nullable=False, server_default="0"),
        sa.Column("opening_date", sa.Date, nullable=False),
        sa.Column("credit_limit_paise", sa.Integer),
        sa.Column("statement_day", sa.Integer),
        sa.Column("due_day", sa.Integer),
        sa.Column("linked_account_id", sa.Integer, sa.ForeignKey("accounts.id")),
        sa.Column("asset_class", sa.String(30), nullable=False, server_default=""),
        sa.Column("is_archived", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        *_ts(),
    )
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("categories.id")),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("is_default", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_hidden", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        *_ts(),
        sa.UniqueConstraint("name", "parent_id"),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=False, index=True),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("value_date", sa.Date),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("txn_type", sa.String(30), nullable=False, index=True),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id"), index=True),
        sa.Column("description", sa.String(300), nullable=False, server_default=""),
        sa.Column("raw_narration", sa.Text, nullable=False, server_default=""),
        sa.Column("payment_method", sa.String(20), nullable=False, server_default="other"),
        sa.Column("reference", sa.String(100), nullable=False, server_default=""),
        sa.Column("fingerprint", sa.String(64), index=True),
        sa.Column("import_id", sa.Integer, index=True),
        sa.Column("transfer_group_id", sa.String(36), index=True),
        sa.Column("tag_source", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("tag_confidence", sa.Float),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="reviewed"),
        sa.Column("is_emi_conversion", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        *_ts(),
    )
    op.create_table(
        "transaction_splits",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "transaction_id",
            sa.Integer,
            sa.ForeignKey("transactions.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("amount_paise", sa.Integer, nullable=False),
    )
    op.create_table(
        "tags",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
    )
    op.create_table(
        "transaction_tags",
        sa.Column("transaction_id", sa.Integer, sa.ForeignKey("transactions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", sa.Integer, sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )

    # Default categories (V0 BR Appendix A)
    from pfos.domain.default_categories import DEFAULT_CATEGORIES

    now = datetime.now(timezone.utc)
    rows, next_id, order = [], 1, 0
    for kind, name, children in DEFAULT_CATEGORIES:
        parent_id = next_id
        rows.append(
            dict(
                id=parent_id,
                name=name,
                parent_id=None,
                kind=kind,
                is_default=True,
                is_hidden=False,
                sort_order=order,
                created_at=now,
                updated_at=now,
            )
        )
        next_id += 1
        order += 1
        for child in children:
            rows.append(
                dict(
                    id=next_id,
                    name=child,
                    parent_id=parent_id,
                    kind=kind,
                    is_default=True,
                    is_hidden=False,
                    sort_order=order,
                    created_at=now,
                    updated_at=now,
                )
            )
            next_id += 1
            order += 1
    op.bulk_insert(categories, rows)


def downgrade():
    for t in ("transaction_tags", "tags", "transaction_splits", "transactions", "categories", "accounts"):
        op.drop_table(t)
