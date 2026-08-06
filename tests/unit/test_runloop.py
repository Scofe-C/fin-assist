"""长驻进程外壳的容错行为。

守的是一个真实发生过的 bug：`docker stop redis` 把 streamer 打崩了。
而 01-infra-scheduling.md §4 把「Redis 无持久化，重启后 key 全空」写成了
**预期事件**。正确行为是进程活着、心跳停、探针判不健康——
「进程死了」和「进程活着但功能不可用」必须能分开观察。

00-index.md:72：新增一道防线必须同时加一个用例。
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
    """依赖一直不可用时，循环必须继续转而不是抛出去。"""
    attempts = 0

    async def always_failing():
        nonlocal attempts
        attempts += 1
        raise ConnectionError("redis is down")

    monkeypatch.setattr(_runloop, "open_client", always_failing)
    monkeypatch.setattr(_runloop, "close_client", _async_noop)

    task = await _run_briefly(3)
    assert not task.done(), "依赖故障把进程杀了 —— 这正是要防的 bug"
    assert attempts >= 2, f"只试了 {attempts} 次，说明没有重试"
    await _stop(task)


async def test_recovers_after_outage_without_restart(
    fast_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """依赖恢复后必须自愈，不需要外部重启进程。"""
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
    assert calls["beat"] >= 1, "依赖恢复后心跳没有重新开始"
    await _stop(task)


async def test_stop_signal_interrupts_the_sleep(fast_settings: None) -> None:
    """收到停止信号要立刻醒，不能等满一个心跳周期。

    否则 SIGTERM 到容器被 SIGKILL 的 10 秒宽限期里，进程可能还在睡。
    """
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    started = loop.time()
    loop.call_later(0.1, stopping.set)

    await _runloop._sleep_or_stop(stopping, seconds=30)

    assert loop.time() - started < 5, "停止信号没有打断 sleep"


async def _async_noop(*args, **kwargs) -> None:
    return None
