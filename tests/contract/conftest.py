"""契约测试的 Postgres 夹具。

需要一个真实的 Postgres（compose 起着即可）。连不上时整个目录 skip 而不是 fail：
tests/unit 必须在没有任何服务的机器上跑得通（CI 的 Windows 矩阵就是这样）。

连接串优先级：TEST_DATABASE_URL > 默认 localhost。
不直接用 DATABASE_URL 是因为它在 compose 里指向服务名 `postgres`，
宿主机上解析不了。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import psycopg
import pytest
import pytest_asyncio
from psycopg.rows import dict_row

DEFAULT_URL = "postgresql://fin:fin@localhost:5432/fin"


def target_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or DEFAULT_URL


@pytest_asyncio.fixture(scope="session")
async def db_available() -> bool:
    try:
        conn = await psycopg.AsyncConnection.connect(target_url(), connect_timeout=3)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"契约测试需要 Postgres（{target_url()}）：{type(exc).__name__}: {exc}")
    await conn.close()
    return True


@pytest_asyncio.fixture
async def conn(db_available: bool) -> AsyncIterator[psycopg.AsyncConnection]:
    """每个测试一条连接，结束时整体回滚——契约测试绝不留下数据。"""
    connection = await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=False
    )
    try:
        yield connection
    finally:
        await connection.rollback()
        await connection.close()
