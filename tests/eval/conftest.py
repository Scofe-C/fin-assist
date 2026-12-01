"""The world, seeded once per module and rolled back.

The Postgres and Redis fixtures are re-exported from `tests.contract.conftest`
rather than rewritten: they carry a skip rule this project argued for once and
should not argue for twice -- only a connection failure skips, because a broad
`except` around a fixture once disguised a psycopg driver bug as "no Postgres
running" and printed a green fourteen skips.

The world is seeded **per case**, and that is a correction rather than a default.
It began module-scoped, on the argument that every mode-A tool is a read and
`MemoryTurnStore` writes nowhere, so no case could mutate what the next one sees.
That argument is true and it was not the binding constraint: `asyncio_mode = auto`
gives each test function its own event loop, and a module-scoped connection
belongs to the loop of whichever test ran first. Two cases passed and the third
failed inside a tool for a reason that had nothing to do with the tool. Seeding is
five inserts; a fixture whose lifetime disagrees with the loop's is a class of
flake nobody should have to diagnose twice.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
import pytest_asyncio
import redis.exceptions
from psycopg.rows import dict_row
from redis.asyncio import Redis

from evals.harness import World, seed
from tests.conftest import missing_service, unreachable
from tests.contract.conftest import target_redis_url, target_url

WORLD_ID = "demo-2026-08"

# A backstop behind the TCP probe: psycopg's async connect has no default bound.
CONNECT_TIMEOUT_SECONDS = 5


@pytest_asyncio.fixture
async def world_conn(pytestconfig: pytest.Config) -> AsyncIterator[psycopg.AsyncConnection]:
    why = unreachable(target_url(), 5432)
    if why is not None:
        missing_service(pytestconfig, f"Postgres unreachable: {why}")
    try:
        connection = await psycopg.AsyncConnection.connect(
            target_url(),
            row_factory=dict_row,
            autocommit=False,
            connect_timeout=CONNECT_TIMEOUT_SECONDS,
        )
    except psycopg.OperationalError as exc:
        missing_service(pytestconfig, f"Postgres unreachable: {exc}")
    try:
        yield connection
    finally:
        # The whole world goes away here. Nothing this tier writes is ever
        # committed, which is also what lets it run against a developer's live
        # stack without touching the demo portfolio.
        await connection.rollback()
        await connection.close()


@pytest_asyncio.fixture
async def world_redis(pytestconfig: pytest.Config) -> AsyncIterator[Redis]:
    # `store.lastprice` memoises the registered Lua script per process, and the
    # handle it keeps belongs to the client -- and therefore to the event loop --
    # that registered it. Without this reset the second case in a session gets
    # "Future attached to a different loop" from inside a tool, which reads as a
    # tool fault and is not one. The contract fixture carries the same two calls
    # for the same reason; this one learned it the slower way.
    from app.store.lastprice import reset_script_cache

    why = unreachable(target_redis_url(), 6379)
    if why is not None:
        missing_service(pytestconfig, f"the eval tier needs Redis at {target_redis_url()}: {why}")

    # Database 15 in the URL rather than through a later SELECT, which is the
    # contract fixture's own reasoning: SELECT binds one connection and a pooled
    # client would hand the next command a connection still on database 0. And 15
    # rather than 0 because this tier writes `lp:*`, which on a developer's live
    # stack is where the streamer keeps the real last prices.
    parsed = urlparse(target_redis_url())
    scratch = urlunparse(parsed._replace(path="/15"))
    client = Redis.from_url(scratch, decode_responses=True, socket_connect_timeout=3)
    try:
        await client.ping()
    except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError) as exc:
        await client.aclose()
        missing_service(
            pytestconfig, f"the eval tier needs Redis at {target_redis_url()}: {exc}"
        )
    await client.flushdb()
    reset_script_cache()
    try:
        yield client
    finally:
        await client.flushdb()
        reset_script_cache()
        await client.aclose()


@pytest_asyncio.fixture
async def world(world_conn: psycopg.AsyncConnection, world_redis: Redis) -> World:
    return await seed(world_conn, world_redis, WORLD_ID)
