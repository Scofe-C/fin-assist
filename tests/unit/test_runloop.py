"""Fault tolerance of the long-running process shell.

This guards a bug that actually happened: `docker stop redis` took the streamer
process down with it. Block 01 section 4 treats "Redis has no persistence, all
keys are gone after a restart" as an expected event, so the correct behaviour
is process alive, heartbeat stopped, probe unhealthy. "The process died" and
"the process is alive but not functioning" must stay separately observable.

Adding a defence means adding a test for it.
"""

from __future__ import annotations

import asyncio
import contextlib

import pytest

from app.services import _runloop


class _FakeSettings:
    heartbeat_interval_seconds = 1
    heartbeat_stale_factor = 3


@pytest.fixture
def fast_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_runloop, "get_settings", lambda: _FakeSettings())
    monkeypatch.setattr(_runloop, "configure", lambda *a, **k: None)
    monkeypatch.setattr(_runloop, "MAX_BACKOFF_SECONDS", 1)


async def _async_noop(*args, **kwargs) -> None:
    return None


async def _run_briefly(seconds: int = 3) -> asyncio.Task:
    task = asyncio.create_task(_runloop.run("worker"))
    await asyncio.sleep(seconds)
    return task


async def _stop(task: asyncio.Task) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def test_survives_dependency_outage(
    fast_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While a dependency stays down the loop must keep turning, not raise."""
    attempts = 0

    async def always_failing():
        nonlocal attempts
        attempts += 1
        raise ConnectionError("redis is down")

    monkeypatch.setattr(_runloop, "open_client", always_failing)
    monkeypatch.setattr(_runloop, "close_client", _async_noop)

    task = await _run_briefly(3)
    assert not task.done(), "a dependency failure killed the process -- the exact bug guarded here"
    assert attempts >= 2, f"only {attempts} attempt(s); it is not retrying"
    await _stop(task)


async def test_recovers_after_outage_without_restart(
    fast_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once the dependency is back the process heals itself, with no external
    restart."""
    calls = {"open": 0, "beat": 0}

    async def flaky_open():
        calls["open"] += 1
        if calls["open"] <= 2:
            raise ConnectionError("redis is down")
        return object()

    async def fake_beat(client, role, ttl_seconds):
        calls["beat"] += 1

    monkeypatch.setattr(_runloop, "open_client", flaky_open)
    monkeypatch.setattr(_runloop, "close_client", _async_noop)
    monkeypatch.setattr(_runloop, "beat", fake_beat)

    task = await _run_briefly(4)
    assert not task.done()
    assert calls["beat"] >= 1, "the heartbeat did not resume after recovery"
    await _stop(task)


async def test_stop_signal_interrupts_the_sleep(fast_settings: None) -> None:
    """A stop signal must wake the loop immediately, not after a full period.

    Otherwise the process could still be sleeping through the ten-second grace
    window between SIGTERM and SIGKILL.
    """
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    started = loop.time()
    loop.call_later(0.1, stopping.set)

    await _runloop.sleep_or_stop(stopping, seconds=30)

    assert loop.time() - started < 5, "the stop signal did not interrupt the sleep"


@pytest.mark.asyncio
async def test_a_millisecond_wait_wakes_on_the_stop_event() -> None:
    """Every wait in a long-running process has to go through here.

    A bare asyncio.sleep in the shutdown path sets a silent floor on how long
    shutdown takes. Once that floor crosses the container's grace period,
    SIGTERM stops being a termination and becomes a kill -- and the exit path
    it was supposed to run simply does not happen. That is how the streamer's
    final flush of the in-progress minute went missing, and nothing about the
    symptom pointed at a sleep inside a replay file reader.
    """
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    started = loop.time()
    loop.call_later(0.05, stopping.set)

    await _runloop.sleep_millis_or_stop(stopping, 5000)

    assert loop.time() - started < 1.0


@pytest.mark.asyncio
async def test_a_millisecond_wait_sleeps_out_its_full_time_otherwise() -> None:
    """Windows parity: the margin here is wide on purpose.

    The monotonic clock's granularity on Windows is about 15.6 ms, so a timer
    can both fire and be measured up to one tick early. The first version
    slept 60 ms and asserted 50, which passed on its own and failed in the
    full run -- a flake, and a flake is worse than a missing test because it
    trains people to re-run.
    """
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    started = loop.time()

    await _runloop.sleep_millis_or_stop(stopping, 150)

    assert loop.time() - started >= 0.08
    assert not stopping.is_set()
