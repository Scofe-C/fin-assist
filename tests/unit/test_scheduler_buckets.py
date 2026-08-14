"""Bucket functions decide the cadence, so they are the thing worth pinning.

The scheduler keeps no state: every tick enqueues every kind with its current
bucket, and UNIQUE (kind, idempotency_key) collapses the duplicates. That makes
correctness entirely a property of these pure functions -- if a bucket function
returned a value that changed more often than intended, the job would run more
often than intended, and nothing else in the system would notice.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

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


def test_schedule_validation_catches_a_missing_handler(monkeypatch: pytest.MonkeyPatch):
    """Adversarial case for that defence: an unregistered kind must be rejected."""
    bogus = scheduler.Periodic("no_such_kind", scheduler.daily_bucket, "test")
    monkeypatch.setattr(scheduler, "SCHEDULE", (bogus,))
    with pytest.raises(scheduler.ScheduleError, match="no_such_kind"):
        scheduler.validate_schedule()
