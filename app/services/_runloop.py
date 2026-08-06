"""Shared shell for long-running processes: heartbeat, dependency tolerance,
graceful shutdown.

In Unit 1 both streamer and worker are nothing but this shell. Factoring it out
is not speculative abstraction -- from day one both processes need identical
"write a heartbeat / survive a dependency blip / handle SIGTERM / shut down
cleanly" behaviour, and any divergence there shows up as intermittent dirty
state on container restart.

A dependency outage must not kill the process. The first version had no try
block, and `docker stop redis` took streamer down with it. But Block 01
section 4 treats "Redis has no persistence, every key is gone after a restart"
as an expected event -- a cold start degrades to INSUFFICIENT_DATA, it does not
kill anything. The correct behaviour is: process alive, heartbeat stopped,
probe reports unhealthy. "The process died" and "the process is alive but not
functioning" are two different failure states and must stay separately
observable.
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

# Backoff ceiling while a dependency is unavailable. No unbounded exponential
# backoff: this is a single-user system, and once Redis is back we want to
# reconnect within seconds rather than wait out a window that grew to minutes.
MAX_BACKOFF_SECONDS = 30


def _install_signal_handlers(stopping: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            # Windows' ProactorEventLoop has no add_signal_handler. Running
            # bare on Windows falls back to the default behaviour; inside the
            # container (Linux) the branch above is taken.
            signal.signal(sig, lambda *_: stopping.set())


async def _sleep_or_stop(stopping: asyncio.Event, seconds: int) -> None:
    """Sleep, but wake immediately on a stop signal.

    Without this, SIGTERM would have to wait out a full period.
    """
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

    log.info("process started", extra={"role": role, "heartbeat_interval_s": interval})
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
            except Exception as exc:  # noqa: BLE001  no dependency failure kills us
                consecutive_failures += 1
                # Drop the bad connection so the next pass rebuilds it;
                # otherwise redis-py keeps holding a dead socket.
                await close_client()
                backoff = min(interval * consecutive_failures, MAX_BACKOFF_SECONDS)
                log.warning(
                    "dependency unavailable, backing off",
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
                    "dependency recovered",
                    extra={"role": role, "after_failures": consecutive_failures},
                )
                consecutive_failures = 0

            await _sleep_or_stop(stopping, interval)
    finally:
        await close_client()
        log.info("process stopped", extra={"role": role})
