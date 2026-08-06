"""worker -- job queue consumer, periodic scheduler, and reaper.

Three independent loops in one process:

  heartbeat   every 10s, so the exec probe can tell "alive" from "gone"
  scheduler   enqueues periodic kinds by bucket key
  consumer    drains due jobs, and reaps locks left by a dead worker

Each loop absorbs its own failures. A worker whose Postgres is unreachable
keeps writing heartbeats, because that is what distinguishes "the database is
down" from "the worker is down" -- and those call for different responses.

Still to come: outbox sender, poller (v1 does Frankfurter only), alert_engine,
agent runs.

    python -m app.services.worker
"""

from __future__ import annotations

import asyncio

from app.services import _runloop
from app.services.jobs import drain, reap, tick, validate_schedule, worker_id
from app.store.db import close_pool, open_pool

# How often to look for due jobs. Not the evaluation cadence -- that is decided
# by the bucket functions in the scheduler. This is only how quickly a job that
# became due gets picked up.
POLL_INTERVAL_SECONDS = 2

# The scheduler tick must be no coarser than the smallest bucket it schedules.
# The smallest planned bucket is 30s (send_outbox), so 15s leaves headroom;
# duplicate enqueues are collapsed by the unique constraint, making an extra
# tick cost one index probe.
SCHEDULER_INTERVAL_SECONDS = 15

# The reaper is cheap and only matters after a crash, so it runs slowly.
REAPER_INTERVAL_SECONDS = 60


def _scheduler_loop(stopping: asyncio.Event):
    async def body() -> None:
        await tick()

    return _runloop.resilient_loop("scheduler", stopping, body, SCHEDULER_INTERVAL_SECONDS)


def _consumer_loop(stopping: asyncio.Event):
    worker = worker_id()

    async def body() -> None:
        await drain(worker)

    return _runloop.resilient_loop("consumer", stopping, body, POLL_INTERVAL_SECONDS)


def _reaper_loop(stopping: asyncio.Event):
    async def body() -> None:
        await reap()

    return _runloop.resilient_loop("reaper", stopping, body, REAPER_INTERVAL_SECONDS)


async def main() -> None:
    # Fail here rather than one dead job at a time: a scheduled kind whose
    # handler module was never imported would otherwise fill the queue with
    # dead rows, which reads as "the job is broken" rather than "the job was
    # never wired up".
    validate_schedule()

    await open_pool()
    try:
        await _runloop.run(
            "worker",
            loops=(_scheduler_loop, _consumer_loop, _reaper_loop),
        )
    finally:
        await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
