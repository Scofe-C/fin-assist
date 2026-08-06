"""Alembic 运行环境。

两点值得记：

1. **URL scheme 要改写。** DATABASE_URL 写的是 `postgresql://`，而 SQLAlchemy 的
   `postgresql://` 默认走 psycopg2——我们没装 psycopg2，会直接 ImportError。
   psycopg3 的 dialect 名是 `postgresql+psycopg`，这里统一改写。

2. **target_metadata = None，不做 autogenerate。** DDL 全是 op.execute 的原文 SQL：
   DOMAIN、UNIQUE NULLS NOT DISTINCT、RANGE 分区、partial index 这些
   用 SQLAlchemy 模型表达全是噪音，而且 autogenerate 认不全它们，
   会生成错误的 diff。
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
        raise RuntimeError("环境变量 DATABASE_URL 未配置。见 .env.example。")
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
