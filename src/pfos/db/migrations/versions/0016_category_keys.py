"""Category keys: each default category remembers its taxonomy key, so a renamed category still maps

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("categories") as b:
        b.add_column(sa.Column("key", sa.String(40), nullable=False, server_default=""))
    from pfos.parakh.categories import DEFAULT_KEYS

    conn = op.get_bind()
    cats = sa.table("categories", sa.column("id"), sa.column("name"), sa.column("kind"), sa.column("key"))
    for cid, name, kind in conn.execute(sa.select(cats.c.id, cats.c.name, cats.c.kind)).all():
        key = DEFAULT_KEYS.get((kind, name))
        if key:
            conn.execute(cats.update().where(cats.c.id == cid).values(key=key))


def downgrade():
    with op.batch_alter_table("categories") as b:
        b.drop_column("key")
