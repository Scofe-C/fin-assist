"""Alembic runtime environment.

Two things worth recording:

1. The URL scheme has to be rewritten. DATABASE_URL says `postgresql://`, and
   SQLAlchemy resolves that to psycopg2, which is not installed -- it would
   fail with an ImportError that says nothing about the real cause. psycopg3's
   dialect name is `postgresql+psycopg`, so the scheme is rewritten here in one
   place.

2. target_metadata is None and autogenerate is not used. Every DDL statement is
   raw SQL through op.execute: DOMAINs, UNIQUE NULLS NOT DISTINCT, RANGE
   partitions and partial indexes are all noise when expressed through
   SQLAlchemy models, and autogenerate does not fully see them anyway -- it
   would produce wrong diffs.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("environment variable DATABASE_URL is not set; see .env.example")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    elif url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    config.set_main_option("sqlalchemy.url", database_url())
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
