"""The runner discards the work of a worker whose lease was taken away.

Real commits on real connections: the claim is about what survives in Postgres when
the reaper and a second worker act while the first handler is still inside tx2.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from app.services.jobs import registry, runner
from app.settings import get_settings
from app.store import jobs as job_store
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

KIND = "__fence_runner_test__"
PROBE = "fence_probe_test"
TRACEPARENT = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"


@pytest.fixture
async def setup(
    monkeypatch: pytest.MonkeyPatch, db_available: bool
) -> AsyncIterator[psycopg.AsyncConnection]:
    monkeypatch.setenv("DATABASE_URL", target_url())
    get_settings.cache_clear()
    await open_pool()
    conn = await psycopg.AsyncConnection.connect(target_url(), row_factory=dict_row)
    await conn.execute(f"CREATE TABLE IF NOT EXISTS {PROBE} (writer text NOT NULL)")
    await conn.commit()
    try:
        yield conn
    finally:
        registry._REGISTRY.pop(KIND, None)
        await conn.rollback()
        await conn.execute("DELETE FROM job WHERE kind = %s", (KIND,))
        await conn.execute(f"DROP TABLE IF EXISTS {PROBE}")
        await conn.commit()
        await conn.close()
        await close_pool()
        get_settings.cache_clear()


@pytest.mark.parametrize("handler_raises", [False, True])
async def test_a_worker_that_lost_its_lease_leaves_no_trace(
    setup: psycopg.AsyncConnection, handler_raises: bool
) -> None:
    """A is slow, the reaper takes the job back, B claims it, then A finishes.

    A's own write and A's verdict on the job (done, or failed) must both be dropped;
    the row stays B's.
    """
    started, release = asyncio.Event(), asyncio.Event()

    @registry.register(KIND)
    async def slow(conn, payload, meta) -> None:  # noqa: ANN001
        await conn.execute(f"INSERT INTO {PROBE} VALUES ('worker-a')")
        started.set()
        await release.wait()
        if handler_raises:
            raise RuntimeError("late failure")

    job_id = await job_store.enqueue(setup, KIND, {}, TRACEPARENT, idempotency_key="race")
    await setup.commit()

    run_a = asyncio.create_task(runner.run_one("worker-a"))
    await asyncio.wait_for(started.wait(), timeout=10)

    await setup.execute(
        "UPDATE job SET locked_at = now() - interval '10 minutes' WHERE id=%s", (job_id,)
    )
    reaped = await job_store.reap_stale(setup)
    claimed = await job_store.dequeue(setup, "worker-b")
    await setup.commit()
    assert reaped == job_store.Reaped(requeued=1, dead=0)
    assert claimed is not None and claimed.id == job_id

    release.set()
    assert await asyncio.wait_for(run_a, timeout=10) is True

    cur = await setup.execute(f"SELECT count(*) AS n FROM {PROBE}")
    assert (await cur.fetchone())["n"] == 0, "worker-a's handler write was committed"
    cur = await setup.execute(
        "SELECT state, locked_by, last_error FROM job WHERE id=%s", (job_id,)
    )
    row = await cur.fetchone()
    assert row["state"] == "running" and row["locked_by"] == "worker-b"
    assert row["last_error"] == job_store.REAPED_ERROR


async def _run_with_handler(setup, body, key):  # noqa: ANN001
    """Register `body` as the handler, enqueue one job, start worker-a on it."""
    started = asyncio.Event()

    @registry.register(KIND)
    async def handler(conn, payload, meta) -> None:  # noqa: ANN001
        started.set()
        await body()

    job_id = await job_store.enqueue(setup, KIND, {}, TRACEPARENT, idempotency_key=key)
    await setup.commit()
    task = asyncio.create_task(runner.run_one("worker-a"))
    await asyncio.wait_for(started.wait(), timeout=10)
    return job_id, task


async def _state(setup: psycopg.AsyncConnection, job_id: int) -> str:
    cur = await setup.execute("SELECT state FROM job WHERE id=%s", (job_id,))
    state = (await cur.fetchone())["state"]
    await setup.commit()
    return state


async def test_a_slow_handler_keeps_its_lease(
    setup: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the heartbeat, a job outliving STALE_LOCK is reaped and, under the
    fence, its work is thrown away on every attempt until it goes dead."""
    monkeypatch.setattr(runner, "HEARTBEAT_SECONDS", 0.2)
    job_id, task = await _run_with_handler(setup, lambda: asyncio.sleep(1.5), "slow")

    await asyncio.sleep(1.2)
    reaped = await job_store.reap_stale(setup, older_than=timedelta(seconds=1))
    await setup.commit()
    assert reaped == job_store.Reaped(requeued=0, dead=0)

    assert await asyncio.wait_for(task, timeout=10) is True
    assert await _state(setup, job_id) == "done"


async def test_a_hung_handler_stops_being_renewed(
    setup: psycopg.AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A heartbeat with no ceiling would keep a hung handler's job 'running' for ever."""
    monkeypatch.setattr(runner, "HEARTBEAT_SECONDS", 0.1)
    monkeypatch.setattr(runner, "MAX_LEASE_SECONDS", 0.3)
    release = asyncio.Event()
    job_id, task = await _run_with_handler(setup, release.wait, "hung")

    await asyncio.sleep(1.0)
    reaped = await job_store.reap_stale(setup, older_than=timedelta(seconds=0.5))
    await setup.commit()
    assert reaped == job_store.Reaped(requeued=1, dead=0)

    release.set()
    assert await asyncio.wait_for(task, timeout=10) is True
    assert await _state(setup, job_id) == "queued", "the late finish must not mark it done"
