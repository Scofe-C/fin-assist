"""Bucket functions decide the cadence, so they are the thing worth pinning.

The scheduler keeps no state: every tick enqueues every kind with its current
bucket, and UNIQUE (kind, idempotency_key) collapses the duplicates. That makes
correctness entirely a property of these pure functions -- if a bucket function
returned a value that changed more often than intended, the job would run more
often than intended, and nothing else in the system would notice.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from app.services.jobs import scheduler


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_minute_bucket_is_stable_within_a_minute():
    a = scheduler.minute_bucket(utc(2026, 8, 5, 14, 23, 0))
    b = scheduler.minute_bucket(utc(2026, 8, 5, 14, 23, 59))
    assert a == b == "2026-08-05T14:23Z"


def test_minute_bucket_changes_on_the_boundary():
    before = scheduler.minute_bucket(utc(2026, 8, 5, 14, 23, 59))
    after = scheduler.minute_bucket(utc(2026, 8, 5, 14, 24, 0))
    assert before != after


def test_half_minute_bucket_splits_the_minute_in_two():
    first = scheduler.half_minute_bucket(utc(2026, 8, 5, 14, 23, 0))
    still_first = scheduler.half_minute_bucket(utc(2026, 8, 5, 14, 23, 29))
    second = scheduler.half_minute_bucket(utc(2026, 8, 5, 14, 23, 30))
    assert first == still_first == "2026-08-05T14:23:00Z"
    assert second == "2026-08-05T14:23:30Z"


def test_daily_and_monthly_buckets():
    assert scheduler.daily_bucket(utc(2026, 8, 5, 23, 59, 59)) == "2026-08-05"
    assert scheduler.monthly_bucket(utc(2026, 8, 31, 23, 59, 59)) == "2026-08"
    assert scheduler.monthly_bucket(utc(2026, 9, 1, 0, 0, 0)) == "2026-09"


@pytest.mark.parametrize(
    "bucket_fn",
    [
        scheduler.minute_bucket,
        scheduler.half_minute_bucket,
        scheduler.daily_bucket,
        scheduler.monthly_bucket,
    ],
)
def test_buckets_are_computed_in_utc_regardless_of_input_offset(bucket_fn):
    """The same instant expressed in two zones must produce one bucket.

    Everything is UTC and tz-aware (ARCHITECTURE.md). If a bucket depended on the
    caller's offset, a worker in a different timezone would enqueue a second
    job for the same instant and both would run.
    """
    instant_utc = utc(2026, 8, 5, 14, 23, 10)
    instant_shifted = instant_utc.astimezone(timezone(timedelta(hours=9)))
    assert bucket_fn(instant_utc) == bucket_fn(instant_shifted)


def test_every_scheduled_kind_has_a_handler():
    """The startup check itself, exercised without starting the worker.

    A scheduled kind whose handler module was never imported would otherwise
    fill the queue with dead rows -- which reads as "the job is broken" rather
    than "the job was never wired up".
    """
    import app.services.jobs  # noqa: F401  importing registers the handlers

    scheduler.validate_schedule()


def test_the_scheduled_cadences_match_the_job_list():
    """Block 01 section 7 fixes these frequencies, and the cross-block table
    makes registering a job there mandatory. Asserting the pairing here is what
    stops the code and the job list drifting apart -- the drift that table
    exists because of.

    `evaluate_alerts` at one minute is a performance dial, not a semantic one
    (the state machine keys off timestamps). `send_outbox` at 30 seconds is the
    delivery latency a user actually feels.
    """
    cadences = {p.kind: p.bucket.__name__ for p in scheduler.SCHEDULE}
    assert cadences["evaluate_alerts"] == "minute_bucket"
    assert cadences["send_outbox"] == "half_minute_bucket"
    assert cadences["ensure_partitions"] == "monthly_bucket"
    assert cadences["daily_bars"] == "daily_bucket"
    # Twice a day since the FX window moved to today. A daily reference rate is
    # published once per working day at an hour this codebase does not model, so a
    # single fixed-hour run either always precedes the publication or always follows
    # it. This assertion failing when the cadence moved is the gate working: the
    # Block 01 job list has to move with it.
    assert cadences["daily_fx"] == "twice_daily_bucket"
    # Both daily, and both on the plain daily bucket rather than being spaced by
    # the clock offsets Block 01 section 7 sketches. A fixed +90/+120 minutes would
    # encode an assumption about how long the poller takes; the prerequisite check
    # inside each handler does not, and it is the thing that actually orders them.
    assert cadences["compute_portfolio_metric"] == "daily_bucket"
    assert cadences["evaluate_trend_alerts"] == "daily_bucket"
    # Daily and on nobody's chain. Its clock is the calendar one a preference
    # proposal was created on, so it is the first daily kind here with no market in
    # it at all -- which is why the assertion below finds no trading day on it.
    assert cadences["expire_stale_proposals"] == "daily_bucket"


def test_schedule_validation_catches_a_missing_handler(monkeypatch: pytest.MonkeyPatch):
    """Adversarial case for that defence: an unregistered kind must be rejected."""
    bogus = scheduler.Periodic("no_such_kind", scheduler.daily_bucket, "test")
    monkeypatch.setattr(scheduler, "SCHEDULE", (bogus,))
    with pytest.raises(scheduler.ScheduleError, match="no_such_kind"):
        scheduler.validate_schedule()


def test_only_the_kinds_something_can_depend_on_carry_a_trading_day():
    """`job.trading_day` is what `store/jobs.is_kind_done` filters on, so a kind
    that leaves it NULL can never be a prerequisite -- which was true of every
    scheduled kind until Unit 11. It stays None for the kinds nothing waits for,
    because a column meaning "not applicable" should not be given a plausible
    value.

    Unit 27 added the first kinds that both carry a stamp and *read* one: the two
    daily jobs check `is_kind_done` for their prerequisite, so they need the column
    to be filled in on the kind they depend on **and** on themselves -- the second
    because `evaluate_trend_alerts` depends on `compute_portfolio_metric` in turn.
    `evaluate_alerts`, `send_outbox` and `ensure_partitions` stay None: nothing
    waits for any of them.

    Unit 29 added `agent_report`, which reads `is_kind_done` for
    `compute_portfolio_metric` and so needs the same stamp. Worth noting what the
    stamp is **not** used for there: which reporting periods have closed is a
    calendar question answered by `domain/report_period` from the date alone, and
    keeping the two apart is what stops a poller bookkeeping value from deciding
    when a month ended.

    Unit 30d-1 added `expire_stale_proposals`, which is daily and is deliberately
    **not** in the set below. Nothing waits on it, and its own question -- has a
    reader left this card alone for thirty days -- is answered by the calendar
    whether or not any exchange was open.
    """
    carried = {p.kind for p in scheduler.SCHEDULE if p.trading_day is not None}
    assert carried == {
        "daily_bars",
        "daily_fx",
        "compute_portfolio_metric",
        "evaluate_trend_alerts",
        "agent_report",
    }


def test_the_daily_chain_stamps_one_day_so_a_prerequisite_can_be_found():
    """Every link in the chain must compute the trading day the same way.

    `is_kind_done(kind, day)` is an equality match on the column, so a kind that
    derived the day even slightly differently from the kind it depends on would
    never see its prerequisite as done -- and the symptom is not an error, it is a
    job that waits out its attempts and dies every single day.

    `daily_bars` uses `settled_utc_day`, and so do both new kinds. `daily_fx` is
    deliberately *not* in this set: it is nobody's prerequisite here and its stamp
    answers a different question, which is exactly what the test above asserts.
    """
    chain = {"daily_bars", "compute_portfolio_metric", "evaluate_trend_alerts"}
    stamps = {p.trading_day for p in scheduler.SCHEDULE if p.kind in chain}
    assert stamps == {scheduler.bars_data_day}


def test_the_stamped_day_is_the_one_the_data_covers_not_the_one_it_runs_on():
    """The stamp answers "which day's data is this", and the answer differs by kind.

    `daily_bucket` fires at 00:00 UTC and the bar poller works `through = yesterday`,
    because a bar for today does not exist until the session closes. Stamping the
    run's own date made `is_kind_done(kind, D)` answer true off a run that had
    delivered D-1. Tokyo 08:30 on the 18th is 23:30 UTC on the 17th, so the bar data
    day is the 16th.

    The FX rule is **not** the same date, and asserting that here is the point. A
    daily reference rate is published mid-session and is final when it appears, so
    the FX poller works through today and a run that fetched the 17th must be stamped
    the 17th. Both kinds were briefly stamped with the bars rule, so a run that had
    delivered 08-18's rate was recorded as being about 08-17.
    """
    late_in_tokyo = datetime(2026, 8, 18, 8, 30, tzinfo=timezone(timedelta(hours=9)))
    assert scheduler.bars_data_day(late_in_tokyo) == date(2026, 8, 16)
    assert scheduler.fx_data_day(late_in_tokyo) == date(2026, 8, 17)
    assert scheduler.bars_data_day(late_in_tokyo) != scheduler.fx_data_day(late_in_tokyo)


@pytest.mark.asyncio
async def test_tick_passes_each_kind_its_own_trading_day(monkeypatch: pytest.MonkeyPatch):
    """The regression guard for the defect itself.

    `tick()` called enqueue without `trading_day`, so the column was NULL for
    every scheduled job and the daily chain's prerequisite check could not match
    anything. Asserting the boring half too -- that the per-minute kinds still
    pass None -- because that is the half a careless fix would break.

    The date is the 17th for a run at 00:00 on the 18th: the stamp names the day
    the bars are *for*, and the first version of this test pinned the run's own
    date because that is what the code did.
    """
    calls: list[tuple[str, object]] = []

    class FakeConn:
        async def commit(self) -> None:
            return None

    @asynccontextmanager
    async def fake_connection():
        yield FakeConn()

    async def fake_enqueue(conn, kind, payload, traceparent, **kwargs):
        calls.append((kind, kwargs.get("trading_day")))
        return None  # deduplicated, so tick counts nothing and logs nothing

    monkeypatch.setattr(scheduler, "connection", fake_connection)
    monkeypatch.setattr(scheduler.job_store, "enqueue", fake_enqueue)

    moment = datetime(2026, 8, 18, 0, 0, 3, tzinfo=UTC)
    assert await scheduler.tick(moment) == 0

    passed = dict(calls)
    assert passed["daily_bars"] == date(2026, 8, 17)
    # A day later than daily_bars from the same tick, because the FX poller reaches
    # through today while the bar poller stops at yesterday. One tick carrying two
    # different data days is the claim; one shared rule is what this guards against.
    assert passed["daily_fx"] == date(2026, 8, 18)
    assert passed["daily_bars"] != passed["daily_fx"], (
        "a shared rule would stamp an FX run that fetched today as being about "
        "yesterday, which is the conflation this unit exists to remove"
    )
    assert passed["evaluate_alerts"] is None
    assert passed["send_outbox"] is None
    assert passed["ensure_partitions"] is None


def test_twice_daily_bucket_splits_at_noon_utc():
    """Two buckets a day and the boundary is exactly noon, so the `pm` run -- the one
    that normally lands the day's published rate -- cannot be merged with the morning's
    by a timezone conversion."""
    from datetime import UTC, datetime

    def bucket(hour: int, minute: int = 0) -> str:
        return scheduler.twice_daily_bucket(
            datetime(2026, 8, 18, hour, minute, tzinfo=UTC)
        )

    assert bucket(0) == "2026-08-18/am"
    assert bucket(11, 59) == "2026-08-18/am"
    assert bucket(12) == "2026-08-18/pm"
    assert bucket(23, 59) == "2026-08-18/pm"


def test_twice_daily_bucket_is_stable_across_timezones():
    """A bucket is a UTC fact. The same instant expressed in two zones is one run, or
    the unique constraint stops collapsing duplicates and the job fires twice."""
    from datetime import UTC, datetime, timedelta, timezone

    instant = datetime(2026, 8, 18, 15, 30, tzinfo=UTC)
    shifted = instant.astimezone(timezone(timedelta(hours=8)))
    assert scheduler.twice_daily_bucket(instant) == scheduler.twice_daily_bucket(shifted)


def test_twice_daily_bucket_gives_two_distinct_keys_per_day():
    """The boring half, and the one that would break silently: if both runs produced
    the same key the unique constraint would collapse them and the cadence change
    would be a no-op with nothing failing."""
    from datetime import UTC, datetime

    morning = scheduler.twice_daily_bucket(datetime(2026, 8, 18, 6, tzinfo=UTC))
    evening = scheduler.twice_daily_bucket(datetime(2026, 8, 18, 18, tzinfo=UTC))
    assert morning != evening
    next_morning = scheduler.twice_daily_bucket(datetime(2026, 8, 19, 6, tzinfo=UTC))
    assert next_morning not in (morning, evening)
