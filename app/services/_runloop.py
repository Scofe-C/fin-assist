"""长驻进程的公共外壳：心跳 + 优雅退出。

Unit 1 的 streamer 与 worker 都只有这层外壳，没有业务逻辑。
把外壳抽出来不是投机抽象——两个进程从第一天起就需要完全相同的
「写心跳 / 收 SIGTERM / 收干净」行为，且这个行为一旦不一致就会表现为
容器重启时的偶发脏数据。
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


def _install_signal_handlers(stopping: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            # Windows 的 ProactorEventLoop 不支持 add_signal_handler。
            # 本地裸跑时退化成默认的 KeyboardInterrupt 行为，容器里（Linux）走上面的分支。
            signal.signal(sig, lambda *_: stopping.set())


async def run(role: str, tick: Tick | None = None) -> None:
    configure()
    settings = get_settings()
    interval = settings.heartbeat_interval_seconds
    ttl = interval * settings.heartbeat_stale_factor

    stopping = asyncio.Event()
    _install_signal_handlers(stopping)

    client = await open_client()
    log.info("进程启动", extra={"role": role, "heartbeat_interval_s": interval})
    try:
        while not stopping.is_set():
            set_current(new_traceparent())
            await beat(client, role, ttl_seconds=ttl)
            if tick is not None:
                await tick()
            try:
                await asyncio.wait_for(stopping.wait(), timeout=interval)
            except TimeoutError:
                pass
    finally:
        await close_client()
        log.info("进程已停止", extra={"role": role})
