"""Postgres 连接池。

驱动是 psycopg3：同一个驱动供 alembic（同步）与 app（异步 AsyncConnectionPool）用，
不必为 alembic 再拖一个 psycopg2 进来。NUMERIC 原生返回 Decimal。

池子开得小是刻意的：单用户、内存预算 535MB（01-infra-scheduling.md §9）。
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
    """建池并等第一条连接就绪。重复调用返回同一个池。"""
    global _pool
    if _pool is None:
        # open=False + 显式 await open()：构造函数里开池会在事件循环外做 I/O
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
        raise RuntimeError("连接池尚未打开，先 await open_pool()")
    return _pool


@asynccontextmanager
async def connection() -> AsyncIterator[AsyncConnection]:
    async with get_pool().connection() as conn:
        yield conn
