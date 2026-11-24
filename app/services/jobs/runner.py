"""The queue consumer: claim a job, validate it, run it, record the outcome.

Failure is split into two kinds, and the split is the important part:

  transient   the database was unreachable, a provider returned 500. Retry with
              backoff; the job goes back to 'queued'.
  permanent   the payload no longer validates, or no handler is registered for
              the kind. Go straight to 'dead'. Retrying a shape mismatch burns
              five attempts over an hour and delays the alert that something is
              structurally wrong, which is the opposite of useful.
  waiting     `PrerequisiteNotReady`: the upstream kind has not finished for this
              trading day. Retried on the same backoff as a transient failure and
              logged as its own thing, because a daily chain waiting for
              `daily_bars` is not a handler that broke, and an operator reading
              WARNING "job failed" would go looking for the wrong thing.

Collapsing those into "retry everything" is the usual mistake: a permanently
broken job then looks identical to a busy queue -- and a waiting one identical to
a broken one, which is the same error one step further in.
"""

from __future__ import annotations

import logging
import socket
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError

from app.logging_setup import get_logger
from app.services.jobs.registry import JobMeta, PrerequisiteNotReady, lookup
from app.store import jobs as job_store
from app.store.db import connection
from app.tracing import set_current

log = get_logger(__name__)

# Exponential backoff, capped. The design fixes max_attempts=5 but says nothing
# about spacing, so: 2^attempts minutes, ceiling one hour. Five attempts then
# span roughly 2 + 4 + 8 + 16 + 32 minutes -- long enough to ride out a provider
# outage, short enough that a recovered dependency is picked up the same hour.
BACKOFF_BASE_SECONDS = 60
MAX_BACKOFF = timedelta(hours=1)


def worker_id() -> str:
    """Identifies the lock holder. Host plus pid is enough to tell two replicas
    apart and to trace a stuck lock back to a container."""
    import os

    return f"{socket.gethostname()}:{os.getpid()}"


def backoff_for(attempts: int) -> timedelta:
    # The exponent is clamped before the shift, not after: 2**attempts for a
    # large attempts count builds an integer too big for timedelta to accept,
    # so capping only the resulting timedelta would raise on the way there.
    exponent = min(max(attempts, 0), 20)
    seconds = BACKOFF_BASE_SECONDS * (2**exponent)
    return min(timedelta(seconds=seconds), MAX_BACKOFF)


async def run_one(worker: str) -> bool:
    """Claim and run at most one job. Returns True if one was claimed.

    The claim commits on its own so the lock is visible to other workers
    immediately. The handler then runs in a second transaction that also marks
    the job done, so a crash mid-handler rolls back both and the reaper
    re-queues it.
    """
    async with connection() as conn:
        job = await job_store.dequeue(conn, worker)
        await conn.commit()

    if job is None:
        return False

    set_current(job.traceparent)
    registration = lookup(job.kind)

    if registration is None:
        # Not transient: no amount of retrying registers a handler.
        await _fail(job, f"no handler registered for kind {job.kind!r}", retry=False)
        return True

    try:
        payload = registration.payload_model.model_validate(job.payload)
    except ValidationError as exc:
        await _fail(job, f"payload failed validation: {exc}", retry=False)
        return True

    meta = JobMeta(
        id=job.id,
        kind=job.kind,
        traceparent=job.traceparent,
        attempts=job.attempts,
        trading_day=job.trading_day,
    )

    started = datetime.now(UTC)
    try:
        async with connection() as conn:
            await registration.handler(conn, payload, meta)
            await job_store.mark_done(conn, job.id)
            await conn.commit()
    except PrerequisiteNotReady as waiting:
        # Before the generic clause, or it would never be reached. The job row's
        # own bookkeeping is identical to a transient failure -- back to 'queued'
        # with the same backoff, and 'dead' after `max_attempts` -- because a chain
        # that never completes does need to alert eventually. Only what an operator
        # reads differs.
        await _fail(job, str(waiting), retry=True, waiting=True)
        return True
    except Exception as exc:  # noqa: BLE001  any handler failure is a job failure
        await _fail(job, f"{type(exc).__name__}: {exc}", retry=True)
        return True

    elapsed_ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
    log.info(
        "job done",
        extra={"job_id": job.id, "kind": job.kind, "attempts": job.attempts,
               "duration_ms": elapsed_ms},
    )
    return True


async def _fail(
    job: job_store.Job, error: str, *, retry: bool, waiting: bool = False
) -> None:
    retry_at = datetime.now(UTC) + backoff_for(job.attempts) if retry else None
    async with connection() as conn:
        state = await job_store.mark_failed(conn, job.id, error, retry_at=retry_at)
        await conn.commit()

    # Three outcomes, and the level and the sentence are chosen together because
    # they have to agree: an operator who greps for WARNING and one who reads the
    # message must reach the same conclusion. A wait is INFO while it is still
    # waiting and ERROR once it has run out of attempts -- at that point the chain
    # did not complete for the day, which is a real gap in `portfolio_metric` and
    # not something to find out about later.
    if not waiting:
        message = "job failed"
        level = logging.ERROR if state == "dead" else logging.WARNING
    elif state == "dead":
        message = "job gave up waiting on a prerequisite"
        level = logging.ERROR
    else:
        message = "job waiting on a prerequisite"
        level = logging.INFO

    log.log(
        level,
        message,
        extra={
            "job_id": job.id,
            "kind": job.kind,
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
            "new_state": state,
            "retryable": retry,
            "error": error,
        },
    )


async def drain(worker: str, max_jobs: int = 32) -> int:
    """Run due jobs until the queue is empty or max_jobs is reached.

    The cap keeps one busy tick from starving the heartbeat: the shell writes
    its heartbeat between drains, and a worker that never yields would be
    reported unhealthy while doing exactly what it should.
    """
    done = 0
    while done < max_jobs:
        if not await run_one(worker):
            break
        done += 1
    return done


async def reap(older_than: timedelta = job_store.STALE_LOCK) -> job_store.Reaped:
    async with connection() as conn:
        reaped = await job_store.reap_stale(conn, older_than)
        await conn.commit()
    if reaped.requeued:
        log.warning("reclaimed stale jobs", extra={"count": reaped.requeued})
    if reaped.dead:
        log.error(
            "stale jobs out of attempts, now dead", extra={"count": reaped.dead}
        )
    return reaped
