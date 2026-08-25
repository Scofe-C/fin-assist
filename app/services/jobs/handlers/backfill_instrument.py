"""backfill_instrument -- daily bars for an instrument that has just been created.

The first **event-driven** kind that is about a row somebody made rather than about a
bucket of time, and the first with no market in it at the other end: nothing waits on it
and it stamps no `trading_day`, because "does this instrument have a history yet" is not
a question about a trading day. `expire_stale_proposals` is the other `trading_day IS
NULL` kind and it is daily; this one has no schedule at all, so
`scheduler.validate_schedule` -- which only checks that *scheduled* kinds have handlers --
would not notice it going unregistered. `tests/unit/test_job_registry.py` asserts it is,
because the only other symptom is a job going `dead` for lack of a handler.

## Why it is a job and not part of the write

`POST /v1/instruments` is a request somebody is waiting on, and a three-year fetch is
tens of seconds of network across two providers. More than that: the create and the
backfill must not share a fate. A provider that is down at the moment somebody adds an
instrument should not lose them the instrument -- the row is correct, the history is
missing, and the job runtime's own retry is what closes the gap.

The enqueue is in the **create's own transaction**, which is the property that matters:
an instrument that exists and a backfill that will run commit together or not at all,
the same reason the alert write and its outbox row share one. There is no path that
creates the row and forgets to schedule its history.

## Dailies only, and the minute bars are named rather than forgotten

`scripts/backfill_minute_bars.py` says in its own docstring that a scheduled minute path
is a separate decision with its own `trading_day`, and the consequence of not having one
here is already designed for: portfolio-scope `1D` needs one UTC day covering **every**
holding, so a new holding with no minute history makes that window answer the
`intraday_session` refusal **by name**, with copy saying the bars are obtainable and are
not collected yet. That is an honest degradation rather than a break -- and it is a
degradation for every other holding too, so it is in the runbook and not only here.

## The partitions

`daily_bar` is partitioned by month and a three-year reach spans about 37 of them. A row
landing in `daily_bar_default` does not merely raise a gauge: Postgres then refuses to
create that month's real partition, because attaching one revalidates DEFAULT's implicit
constraint. So `ensure_months` runs first, inside this handler's own transaction --
`scripts/backfill_daily_bars.py` commits its partitions separately because it wants them
to survive a later refusal, and a handler cannot: its writes and the job being marked done
commit together by design, so a crash rolls back the partitions with everything else,
which is the correct outcome here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, Field

from app.logging_setup import get_logger
from app.services import ingest_poll
from app.services.jobs.registry import JobMeta, register
from app.services.partitions import ensure_months
from app.store import instruments as instrument_store

log = get_logger(__name__)

KIND = "backfill_instrument"

# How far back a new instrument's history reaches. Three years is what
# `scripts/backfill_daily_bars.py` takes by default and what Unit 19 loaded for the
# equities, so a created instrument arrives with the same depth as a seeded one -- which
# is what `risk_model`'s estimators and a report's period arithmetic are calibrated
# against.
DEFAULT_YEARS = 3


class Payload(BaseModel):
    """Which instrument, and how far back.

    `extra="forbid"` and **every field defaulted**, which is the rule
    `ARCHITECTURE.md` states for any job payload: a payload is a wire contract between
    two deploys, `extra="forbid"` makes an added field breaking backwards, the runner
    calls an invalid payload *permanent*, and `dead` is not undone by re-deploying.
    Eight jobs went that way in Unit 29d. `instrument_id` carries a default it can never
    legitimately have for the same reason -- a payload written by an older build must
    fail on the lookup, where the log names the instrument, rather than on validation,
    where it names a field.
    """

    model_config = ConfigDict(extra="forbid")

    instrument_id: int = Field(default=0)
    years: int = Field(default=DEFAULT_YEARS, ge=1, le=20)


@register(KIND, Payload)
async def handle(conn: AsyncConnection, payload: Payload, meta: JobMeta) -> None:
    instruments = await instrument_store.by_ids(conn, [payload.instrument_id])
    instrument = instruments.get(payload.instrument_id)
    if instrument is None:
        # Permanent, and it raises rather than returning quietly. An instrument that
        # vanished between the enqueue and the run is a referential problem in our own
        # data, and a handler that shrugged would leave a `done` job standing for a
        # backfill that fetched nothing -- the shape `daily_bars` was bitten by when a
        # run in which every source failed still recorded success.
        raise ValueError(f"{KIND}: no instrument {payload.instrument_id}")

    now = datetime.now(UTC)
    start = (now - timedelta(days=365 * payload.years)).date()
    created = await ensure_months(conn, "daily_bar", start, now.date())

    result = await ingest_poll.poll_daily_bars(
        conn,
        catchup_days=365 * payload.years,
        now=now,
        instrument_ids=[payload.instrument_id],
    )
    # A failure the job survives is still a failure somebody should find by grepping for
    # WARNING -- `daily_bars`' rule, and the reason it is here is that this job's failure
    # is quieter: nobody is watching a nightly run, but somebody just pressed a button
    # and is about to look at a chart.
    emit = log.warning if result.failures else log.info
    emit(
        "instrument backfilled",
        extra={
            "job_id": meta.id,
            "instrument_id": payload.instrument_id,
            "symbol": instrument.display_symbol,
            "years": payload.years,
            "partitions_created": created,
            "bars_written": result.written,
            "poll_skipped": result.skipped,
            "poll_failures": result.failures,
        },
    )
    # `raise_if_nothing_landed` is deliberately **not** called. A new instrument whose
    # provider has no history for it -- a symbol that does not exist on the feed, or one
    # listed last week -- writes zero bars and that is the true answer, not a transient
    # failure to retry five times. What must not be silent is a provider that *errored*,
    # which is the branch below.
    if result.failures:
        raise RuntimeError(f"{KIND}: {result.failures}")
