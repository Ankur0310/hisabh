"""M2: import batches, import files, saved (encrypted) statement passwords

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _ts():
    return [sa.Column("created_at", sa.DateTime(timezone=True)), sa.Column("updated_at", sa.DateTime(timezone=True))]


def upgrade():
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="collecting"),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column("committed_at", sa.DateTime(timezone=True)),
        sa.Column("summary_json", sa.Text, nullable=False, server_default="{}"),
        *_ts(),
    )
    op.create_table(
        "import_files",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "batch_id", sa.Integer, sa.ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id"), nullable=False, index=True),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("stored_path", sa.String(500), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False, index=True),
        sa.Column("kind", sa.String(10), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="stored"),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("period_from", sa.Date),
        sa.Column("period_to", sa.Date),
        sa.Column("opening_paise", sa.Integer),
        sa.Column("closing_paise", sa.Integer),
        sa.Column("rows_json", sa.Text, nullable=False, server_default="[]"),
        sa.Column("warnings_json", sa.Text, nullable=False, server_default="[]"),
        sa.Column("errors_json", sa.Text, nullable=False, server_default="[]"),
        sa.Column("n_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("n_new", sa.Integer, nullable=False, server_default="0"),
        sa.Column("n_duplicate", sa.Integer, nullable=False, server_default="0"),
        *_ts(),
    )
    op.create_table(
        "saved_passwords",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id"), index=True),
        sa.Column("ciphertext", sa.Text, nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        *_ts(),
    )


def downgrade():
    for t in ("saved_passwords", "import_files", "import_batches"):
        op.drop_table(t)
