"""Postgres connection pool.

The driver is psycopg3: one driver serves both alembic (sync) and the app
(async AsyncConnectionPool), so there is no need to drag psycopg2 in as well.
NUMERIC comes back as Decimal natively.

The pool is deliberately small: single user, and the whole stack has a
~535 MB RSS budget.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.settings import get_settings

_pool: AsyncConnectionPool | None = None


def _conninfo() -> str:
    return get_settings().database_url


async def open_pool(min_size: int = 1, max_size: int = 4) -> AsyncConnectionPool:
    """Open the pool and wait for the first connection. Idempotent."""
    global _pool
    if _pool is None:
        # open=False plus an explicit await: opening inside the constructor
        # would do I/O outside the event loop.
        _pool = AsyncConnectionPool(
            conninfo=_conninfo(),
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"row_factory": dict_row},
        )
        await _pool.open(wait=True, timeout=30.0)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("connection pool is not open; await open_pool() first")
    return _pool


@asynccontextmanager
async def connection() -> AsyncIterator[AsyncConnection]:
    async with get_pool().connection() as conn:
        yield conn
