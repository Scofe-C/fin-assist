"""Postgres and Redis fixtures for the contract suite.

Needs the real services; having compose up is enough. When one cannot be
reached the tests that need it skip rather than fail: tests/unit must pass on a
machine with no services running at all, which is exactly what the Windows CI
matrix is.

Connection string precedence: TEST_DATABASE_URL / TEST_REDIS_URL, then a
localhost default. DATABASE_URL and REDIS_URL are not used directly because
inside compose they point at the service names `postgres` and `redis`, which do
not resolve from the host.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
import pytest_asyncio
import redis.exceptions
from psycopg.rows import dict_row
from redis.asyncio import Redis

from app.settings import get_settings
from tests.conftest import missing_service
from tests.hermetic import isolate_settings

DEFAULT_URL = "postgresql://fin:fin@localhost:5432/fin"
DEFAULT_REDIS_URL = "redis://localhost:6379/0"


def target_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or DEFAULT_URL


def target_redis_url() -> str:
    return os.environ.get("TEST_REDIS_URL") or DEFAULT_REDIS_URL


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """`Settings` answers from the test services and nothing else: no `.env`, no shell.

    A fixture that needs another value, such as the scratch Redis database, sets it after.
    """
    isolate_settings(monkeypatch, database_url=target_url(), redis_url=target_redis_url())
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture(scope="session")
async def db_available(pytestconfig: pytest.Config) -> bool:
    """Skip only when the server is unreachable; let every other error surface.

    The first version was `except Exception: pytest.skip(...)`, which disguised
    `InterfaceError: Psycopg cannot use the 'ProactorEventLoop'` -- a genuine
    bug -- as "Postgres is not running", and reported 14 tests skipped, green.
    "The service is absent" and "the code is broken" must not share a
    representation; that is the same convention as everywhere else in this
    codebase, applied to test output.

    Under `--require-services` the absence is a failure instead, because a caller
    that declared the service is a caller for whom "not running" is a broken
    promise rather than a machine without compose up. `tests.conftest` owns that
    decision for both fixtures here.
    """
    try:
        conn = await psycopg.AsyncConnection.connect(target_url(), connect_timeout=3)
    except psycopg.OperationalError as exc:
        missing_service(
            pytestconfig, f"contract tests need Postgres at {target_url()}: {exc}"
        )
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


@pytest_asyncio.fixture
async def redis_client(pytestconfig: pytest.Config) -> AsyncIterator[Redis]:
    """A Redis client on a scratch database, flushed before and after.

    Database 15 rather than 0: these tests write lp:* keys, and running them
    against a developer's live compose stack would otherwise wipe the last
    prices the streamer just wrote. Same narrow skip rule as Postgres -- only
    a connection failure skips.

    The script cache is reset alongside, because store.lastprice memoises the
    registered script per process and a client swapped underneath it would
    keep using the old one's handle.
    """
    from app.store.lastprice import reset_script_cache

    # The database index goes in the URL rather than through a later SELECT:
    # SELECT applies to one connection, and a pooled client would hand the
    # next command a connection still pointed at database 0.
    parsed = urlparse(target_redis_url())
    scratch = urlunparse(parsed._replace(path="/15"))

    client = Redis.from_url(scratch, decode_responses=True, socket_connect_timeout=3)
    try:
        await client.ping()
    except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError) as exc:
        await client.aclose()
        missing_service(
            pytestconfig, f"contract tests need Redis at {target_redis_url()}: {exc}"
        )

    await client.flushdb()
    reset_script_cache()
    try:
        yield client
    finally:
        await client.flushdb()
        reset_script_cache()
        await client.aclose()
