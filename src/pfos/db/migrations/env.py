from alembic import context
from sqlalchemy import engine_from_config, pool

from pfos.db.models import Base

cfg = context.config
target_metadata = Base.metadata


def run_migrations_online():
    connectable = engine_from_config(
        cfg.get_section(cfg.config_ini_section) or {"sqlalchemy.url": cfg.get_main_option("sqlalchemy.url")},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
