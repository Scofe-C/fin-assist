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
from datetime import UTC, date, datetime

from app.logging_setup import get_logger

# The day a run's data is *about*, which is not the day it runs: `daily_bucket` fires
# at 00:00 UTC and both daily pollers fetch `through = yesterday`. Stamping today
# would make `is_kind_done(kind, D)` answer true off a run that delivered D-1.
#
# Imported rather than restated, because two definitions of one date rule is the shape
# this codebase has been bitten by four times -- and this direction is the only safe
# one: `app.services.jobs.__init__` imports the handlers for their side effect, so
# `ingest_poll` importing back would meet a half-initialised module.
from app.services.ingest_poll import yesterday as data_day
from app.services.jobs.registry import lookup
from app.store import jobs as job_store
from app.store.db import connection
from app.tracing import new_traceparent, set_current

log = get_logger(__name__)

BucketFn = Callable[[datetime], str]
TradingDayFn = Callable[[datetime], date]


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
    # Which trading day this run belongs to, for the kinds that are a
    # prerequisite for another. Without it `job.trading_day` stays NULL and
    # `store/jobs.is_kind_done` -- which filters on it -- can never match, so no
    # scheduled kind could be depended on at all. None for kinds nothing waits
    # for, because a column that means "not applicable" should not be filled in
    # with a plausible value.
    trading_day: TradingDayFn | None = None


# Only kinds whose handler exists belong here. Adding a kind before its handler
# would mean every enqueued job immediately goes 'dead' for lack of a handler --
# a slow, noisy way to discover a missing import. validate_schedule() below
# turns that into a startup failure instead.
SCHEDULE: tuple[Periodic, ...] = (
    Periodic("evaluate_alerts", minute_bucket, "T1 alert state machine, zero external calls"),
    Periodic("send_outbox", half_minute_bucket, "drain the transactional outbox to SMTP"),
    Periodic("ensure_partitions", monthly_bucket, "pre-create timeseries partitions"),
    Periodic(
        "daily_bars",
        daily_bucket,
        "yesterday's daily bar per bar-provider alias",
        trading_day=data_day,
    ),
    Periodic("daily_fx", daily_bucket, "daily FX rates", trading_day=data_day),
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
                conn,
                spec.kind,
                {},
                traceparent,
                idempotency_key=key,
                trading_day=spec.trading_day(moment) if spec.trading_day else None,
            )
            if job_id is not None:
                inserted += 1
                log.info(
                    "enqueued periodic job",
                    extra={"job_id": job_id, "kind": spec.kind, "bucket": key},
                )
        await conn.commit()

    return inserted
