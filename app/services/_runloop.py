"""长驻进程的公共外壳：心跳 + 依赖抖动容忍 + 优雅退出。

Unit 1 的 streamer 与 worker 都只有这层外壳，没有业务逻辑。
把外壳抽出来不是投机抽象——两个进程从第一天起就需要完全相同的
「写心跳 / 扛住依赖抖动 / 收 SIGTERM / 收干净」行为，且这个行为一旦不一致
就会表现为容器重启时的偶发脏数据。

⚠️ **依赖抖动不能杀进程。** 第一版这里没有 try，结果 `docker stop redis`
直接把 streamer 打崩了。而 01-infra-scheduling.md §4 把「Redis 无持久化，
重启后 key 全空」写成了**预期事件**——冷启动要退化成 INSUFFICIENT_DATA，
而不是让进程死掉。正确行为是：进程活着、心跳停、探针判不健康。
「进程死了」和「进程活着但功能不可用」是两种故障态，必须能分开观察。
"""

from __future__ import annotations

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable

from app.health.heartbeat import beat
from app.logging_setup import configure
from app.settings import get_settings
from app.store.redis import close_client, open_client
from app.tracing import new_traceparent, set_current

log = logging.getLogger(__name__)

Tick = Callable[[], Awaitable[None]]

# 依赖不可用时的重试退避上限。不做无限指数退避：单用户系统，
# Redis 恢复后我们希望秒级重连，而不是等一个已经涨到几分钟的退避窗口。
MAX_BACKOFF_SECONDS = 30


def _install_signal_handlers(stopping: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            # Windows 的 ProactorEventLoop 不支持 add_signal_handler。
            # 本地裸跑时退化成默认行为，容器里（Linux）走上面的分支。
            signal.signal(sig, lambda *_: stopping.set())


async def _sleep_or_stop(stopping: asyncio.Event, seconds: int) -> None:
    """睡 seconds 秒，但收到停止信号就立刻醒——否则 SIGTERM 要等满一个周期。"""
    try:
        await asyncio.wait_for(stopping.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def run(role: str, tick: Tick | None = None) -> None:
    configure()
    settings = get_settings()
    interval = settings.heartbeat_interval_seconds
    ttl = interval * settings.heartbeat_stale_factor

    stopping = asyncio.Event()
    _install_signal_handlers(stopping)

    log.info("进程启动", extra={"role": role, "heartbeat_interval_s": interval})
    consecutive_failures = 0

    try:
        while not stopping.is_set():
            set_current(new_traceparent())
            try:
                client = await open_client()
                await beat(client, role, ttl_seconds=ttl)
                if tick is not None:
                    await tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001  任何依赖故障都不该杀死进程
                consecutive_failures += 1
                # 丢掉坏连接，下一轮重建。不丢的话 redis-py 会一直拿着一个死 socket。
                await close_client()
                backoff = min(interval * consecutive_failures, MAX_BACKOFF_SECONDS)
                log.warning(
                    "依赖不可用，退避后重试",
                    extra={
                        "role": role,
                        "consecutive_failures": consecutive_failures,
                        "backoff_s": backoff,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                await _sleep_or_stop(stopping, backoff)
                continue

            if consecutive_failures:
                log.info(
                    "依赖已恢复",
                    extra={"role": role, "after_failures": consecutive_failures},
                )
                consecutive_failures = 0

            await _sleep_or_stop(stopping, interval)
    finally:
        await close_client()
        log.info("进程已停止", extra={"role": role})
