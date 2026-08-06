"""Postgres fixtures for the contract suite.

Needs a real Postgres; having compose up is enough. When it cannot connect the
whole directory skips rather than fails: tests/unit must pass on a machine with
no services running at all, which is exactly what the Windows CI matrix is.

Connection string precedence: TEST_DATABASE_URL, then a localhost default.
DATABASE_URL is not used directly because inside compose it points at the
service name `postgres`, which does not resolve from the host.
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
    """Skip only when the server is unreachable; let every other error surface.

    The first version was `except Exception: pytest.skip(...)`, which disguised
    `InterfaceError: Psycopg cannot use the 'ProactorEventLoop'` -- a genuine
    bug -- as "Postgres is not running", and reported 14 tests skipped, green.
    "The service is absent" and "the code is broken" must not share a
    representation; that is the same convention as everywhere else in this
    codebase, applied to test output.
    """
    try:
        conn = await psycopg.AsyncConnection.connect(target_url(), connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"contract tests need Postgres at {target_url()}: {exc}")
    await conn.close()
    return True


@pytest.fixture
def db_url(db_available: bool) -> str:
    """For the rare test that needs its own connections (concurrency).

    conn.info.dsn is not a substitute: psycopg strips the password from it, so
    reconnecting with it fails authentication.
    """
    return target_url()


@pytest_asyncio.fixture
async def conn(db_available: bool) -> AsyncIterator[psycopg.AsyncConnection]:
    """One connection per test, rolled back at the end.

    Contract tests never leave data behind.
    """
    connection = await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=False
    )
    try:
        yield connection
    finally:
        await connection.rollback()
        await connection.close()
