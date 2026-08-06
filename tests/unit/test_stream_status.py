"""tick_fault: when silence from the streamer is a fault and when it is not.

The branch table matters more than it looks. Every wrong answer here is
expensive in a specific way: a false positive restarts a healthy container in
a loop, and a false negative reports a streamer whose feed died an hour ago as
healthy.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.health.stream_status import StreamStatus, tick_fault

NOW = datetime(2026, 8, 5, 14, 30, 0, tzinfo=UTC)
MAX_AGE = 90


def status(**overrides) -> StreamStatus:
    base = {
        "source": "replay:dev.jsonl",
        "expects_ticks": True,
        "started_at": NOW - timedelta(hours=1),
        "last_tick_at": NOW - timedelta(seconds=5),
        "accepted": 10,
        "rejected": 0,
        "late": 0,
        "unknown_instrument": 0,
        "future_dated": 0,
        "bars_written": 2,
    }
    base.update(overrides)
    return StreamStatus(**base)  # type: ignore[arg-type]


def test_recent_ticks_are_healthy():
    assert tick_fault(status(), NOW, MAX_AGE) is None


def test_silence_past_the_limit_is_a_fault():
    fault = tick_fault(status(last_tick_at=NOW - timedelta(seconds=120)), NOW, MAX_AGE)
    assert fault is not None
    assert "120s" in fault


def test_silence_from_a_source_that_promises_nothing_is_not_a_fault():
    """A one-shot replay finishing is success, not a dead feed."""
    assert (
        tick_fault(
            status(expects_ticks=False, last_tick_at=NOW - timedelta(hours=2)), NOW, MAX_AGE
        )
        is None
    )


def test_no_tick_yet_within_the_grace_window_is_not_a_fault():
    """Otherwise the health check kills the container before its first tick.

    A restart loop caused entirely by the probe is the worst kind: the logs
    show a process that keeps starting, and nothing points at the check.
    """
    fresh = status(started_at=NOW - timedelta(seconds=30), last_tick_at=None)
    assert tick_fault(fresh, NOW, MAX_AGE) is None


def test_no_tick_at_all_past_the_grace_window_is_a_fault():
    stuck = status(started_at=NOW - timedelta(seconds=300), last_tick_at=None)
    fault = tick_fault(stuck, NOW, MAX_AGE)
    assert fault is not None
    assert "never delivered" in fault


@pytest.mark.parametrize("age", [89, 90])
def test_the_limit_is_inclusive(age: int):
    assert tick_fault(status(last_tick_at=NOW - timedelta(seconds=age)), NOW, MAX_AGE) is None


def test_the_fault_message_names_the_source():
    """The probe's output is the only thing a `docker inspect` shows."""
    fault = tick_fault(
        status(source="binance", last_tick_at=NOW - timedelta(seconds=600)), NOW, MAX_AGE
    )
    assert fault is not None
    assert "binance" in fault
