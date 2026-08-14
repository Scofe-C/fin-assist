"""Periodic scheduling by bucket key.

The worker enqueues rather than executes (Block 01 section 3): the
idempotency key guarantees one run per bucket even across a process restart, a
clock adjustment, or two worker replicas running at once; a crash is retried by
the reaper; each run gets its own trace; and queue depth becomes a health
signal for free.

The mechanism is deliberately not a cron parser and keeps no state. Each
periodic kind supplies a function mapping "now" to a bucket string. Every tick
tries to enqueue every kind with its current bucket, and UNIQUE (kind,
idempotency_key) collapses the duplicates. There is no missed-run bookkeeping
to get wrong, and a worker that was down for an hour simply resumes at the
current bucket instead of stampeding through the backlog.

Note the bucket string carries no `kind:` prefix. The design doc's example used
one because uniqueness used to be global; now that the constraint is
(kind, idempotency_key) the prefix would be redundant.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.logging_setup import get_logger
from app.services.jobs.registry import lookup
from app.store import jobs as job_store
from app.store.db import connection
from app.tracing import new_traceparent, set_current

log = get_logger(__name__)

BucketFn = Callable[[datetime], str]


# -- bucket functions: pure, and the only thing that defines a cadence --------

def minute_bucket(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def half_minute_bucket(now: datetime) -> str:
    utc = now.astimezone(UTC)
    half = 30 if utc.second >= 30 else 0
    return f"{utc.strftime('%Y-%m-%dT%H:%M')}:{half:02d}Z"


def daily_bucket(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m-%d")


def monthly_bucket(now: datetime) -> str:
    return now.astimezone(UTC).strftime("%Y-%m")


@dataclass(frozen=True, slots=True)
class Periodic:
    kind: str
    bucket: BucketFn
    note: str


# Only kinds whose handler exists belong here. Adding a kind before its handler
# would mean every enqueued job immediately goes 'dead' for lack of a handler --
# a slow, noisy way to discover a missing import. validate_schedule() below
# turns that into a startup failure instead.
SCHEDULE: tuple[Periodic, ...] = (
    Periodic("evaluate_alerts", minute_bucket, "T1 alert state machine, zero external calls"),
    Periodic("send_outbox", half_minute_bucket, "drain the transactional outbox to SMTP"),
    Periodic("ensure_partitions", monthly_bucket, "pre-create timeseries partitions"),
)


class ScheduleError(RuntimeError):
    """A scheduled kind has no registered handler."""


def validate_schedule() -> None:
    """Fail at startup, not one dead job at a time.

    Without this the symptom of a forgotten handler import is a queue quietly
    filling with dead rows, which reads as "the job is broken" rather than
    "the job was never wired up".
    """
    missing = [p.kind for p in SCHEDULE if lookup(p.kind) is None]
    if missing:
        raise ScheduleError(
            f"scheduled kinds have no registered handler: {missing}. "
            "Import the handler module in app.services.jobs.handlers."
        )


async def tick(now: datetime | None = None) -> int:
    """Enqueue every periodic kind for its current bucket. Returns how many
    were actually inserted (as opposed to deduplicated)."""
    moment = now or datetime.now(UTC)
    inserted = 0

    async with connection() as conn:
        for spec in SCHEDULE:
            key = spec.bucket(moment)
            traceparent = new_traceparent()
            set_current(traceparent)
            job_id = await job_store.enqueue(
                conn, spec.kind, {}, traceparent, idempotency_key=key
            )
            if job_id is not None:
                inserted += 1
                log.info(
                    "enqueued periodic job",
                    extra={"job_id": job_id, "kind": spec.kind, "bucket": key},
                )
        await conn.commit()

    return inserted
