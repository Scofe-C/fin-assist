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

# The day a run's data is *about*, which is not the day it runs. Stamping the wrong one
# would make `is_kind_done(kind, D)` answer true off a run that delivered some other
# day, so each kind takes the rule its own fetch actually uses.
#
# **Two rules, and they are deliberately not one.** `daily_bucket` fires at 00:00 UTC
# and `poll_daily_bars` stops at each venue's last settled session, because a bar for a
# running session does not exist yet. `poll_daily_fx` fetches `through = today`, because
# a daily reference rate is published mid-session and is final when it appears. They were
# briefly conflated here -- `daily_fx` carried `bars_data_day` while fetching through
# today, so a run that had delivered 08-18 was stamped 08-17 -- which is the exact
# mistake this unit exists to fix, made one file away from the fix.
#
# Imported rather than restated, because two definitions of one date rule is the shape
# this codebase has been bitten by four times -- and this direction is the only safe
# one: `app.services.jobs.__init__` imports the handlers for their side effect, so
# `ingest_poll` importing back would meet a half-initialised module.
#
# **Unit 26b weakened the bars half, and the weakening is on purpose.** The fetch
# bound is now per instrument -- `market_clock.last_settled_session`, because the
# venues in one run do not close together -- and a stamp is one column, so the two
# can no longer be the same value.
#
# What the stamp means is "the nightly run whose data day is D has completed", which
# is the only claim anything makes of it: `is_kind_done` is a prerequisite check for
# a dependent kind and has no production caller yet. It has never meant "a bar for D
# exists" -- on a Monday the US tape's newest bar is Friday's and always was.
#
# **It is not an upper bound over the per-instrument bounds, and calling it one would
# be wrong at any hour but this one.** At 00:00 UTC every venue's last close is
# behind us, so D-1 sits at or above all of them. Move the schedule to 22:00 UTC and
# XNAS's bound becomes *today* while this still answers D-1 -- a run reaching past
# its own stamp. Nothing breaks today; the sentence to keep honest is this one.
from app.services.ingest_poll import fx_through as fx_data_day
from app.services.ingest_poll import settled_utc_day as bars_data_day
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


def twice_daily_bucket(now: datetime) -> str:
    """Two buckets a day, split at noon UTC: `2026-08-18/am` and `2026-08-18/pm`.

    For `daily_fx`, and the cadence is not a preference. A daily reference rate is
    published once per working day at a time this codebase does not model -- the ECB
    fixes mid-afternoon CET -- so a single run at a fixed UTC hour either always
    precedes the publication or always follows it, and which one it is depends on an
    hour nobody chose deliberately. Two runs mean one of them is always after.

    Noon rather than the publication hour on purpose: pinning the split to ~14:00 UTC
    would encode a provider's schedule in a bucket function, and this module's whole
    claim is that a bucket is a pure cadence and nothing else. The `pm` run is the one
    that normally lands the day's rate; the `am` run is what makes a missed `pm` -- a
    restart, a provider outage -- recover the next morning instead of a day later.

    The cadence is only half the change and the smaller half. `poll_daily_fx` bounded
    its window at D-1, so a second run a day would have re-fetched exactly
    the same settled series and upserted nothing at all -- a schedule change that
    provably does nothing. `ingest_poll.fx_through` is the other half.
    """
    utc = now.astimezone(UTC)
    return f"{utc.strftime('%Y-%m-%d')}/{'pm' if utc.hour >= 12 else 'am'}"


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
        trading_day=bars_data_day,
    ),
    Periodic(
        "daily_fx",
        twice_daily_bucket,
        "daily FX rates, twice a day so one run is always after publication",
        trading_day=fx_data_day,
    ),
    # Both daily, both on `bars_data_day`, and the ordering between them is not
    # the scheduler's business: each checks `is_kind_done` for its own prerequisite
    # and waits. That is why they share a bucket function rather than being spaced
    # by the clock offsets Block 01 section 7 sketches -- a fixed +90/+120 minutes
    # encodes an assumption about how long the poller takes, and the completion
    # check does not.
    #
    # `trading_day` is the same function `daily_bars` stamps, which is what makes
    # the chain checkable at all: `is_kind_done` filters on that column, so two
    # kinds that computed the day differently could never match.
    Periodic(
        "compute_portfolio_metric",
        daily_bucket,
        "the portfolio risk block, per user, persisted for the day",
        trading_day=bars_data_day,
    ),
    Periodic(
        "agent_report",
        daily_bucket,
        "freeze the facts for every reporting period that closed on this day",
        trading_day=bars_data_day,
    ),
    Periodic(
        "evaluate_trend_alerts",
        daily_bucket,
        "portfolio-scoped alert rules, against the day's metrics",
        trading_day=bars_data_day,
    ),
    # Daily and **not** stamped with a trading day, unlike the four above it. Its
    # clock is the calendar one a proposal was created on; no market has to be open
    # for a reader to have left a card alone for thirty days, and nothing waits on
    # this kind, so the column stays NULL rather than carrying a plausible value.
    Periodic(
        "expire_stale_proposals",
        daily_bucket,
        "release a pref_key an unjudged proposal has been holding",
    ),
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
