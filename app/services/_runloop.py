"""Shared shell for long-running processes: heartbeat, dependency tolerance,
graceful shutdown, and composing several loops in one process.

streamer runs one loop; worker runs three (heartbeat, scheduler, queue
consumer). Factoring the shell out is not speculative abstraction -- both
processes need identical "write a heartbeat / survive a dependency blip /
handle SIGTERM / shut down cleanly" behaviour, and any divergence shows up as
intermittent dirty state on container restart.

Two properties this file exists to guarantee:

1. **A dependency outage must not kill the process.** The first version had no
   try block and `docker stop redis` took streamer down with it. But Redis runs
   with no persistence, so losing every key is an *expected* event -- a cold
   start degrades to INSUFFICIENT_DATA. The correct behaviour is: process
   alive, heartbeat stopped, probe unhealthy. "The process died" and "the
   process is alive but not functioning" are different failure states and must
   stay separately observable.

2. **One sick loop must not take down its siblings.** Each loop gets its own
   backoff. A worker whose database is unreachable should still be writing
   heartbeats, because that is what distinguishes "Postgres is down" from
   "the worker is down" -- and those need different responses.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Awaitable, Callable

from app.health.heartbeat import ROLES, beat
from app.logging_setup import configure, get_logger
from app.settings import get_settings
from app.store.redis import close_client, open_client
from app.tracing import new_traceparent, set_current

log = get_logger(__name__)

Body = Callable[[], Awaitable[None]]

# Backoff ceiling while a dependency is unavailable. Not unbounded exponential:
# this is a single-user system, and once the dependency is back we want to
# reconnect within seconds rather than wait out a window that grew to minutes.
MAX_BACKOFF_SECONDS = 30


def install_signal_handlers(stopping: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stopping.set)
        except NotImplementedError:
            # Windows' ProactorEventLoop has no add_signal_handler. Running bare
            # on Windows falls back to the default; in the container (Linux) the
            # branch above is taken.
            signal.signal(sig, lambda *_: stopping.set())


async def sleep_millis_or_stop(stopping: asyncio.Event, millis: int) -> None:
    """Sleep, but wake immediately on a stop signal.

    Every wait in a long-running process has to go through here. A plain
    asyncio.sleep anywhere in the shutdown path silently sets a floor on how
    long shutdown takes, and once that floor crosses the container's grace
    period the process stops being terminated and starts being killed --
    losing whatever its exit path was supposed to do. That is not a
    hypothetical: the replay source paced itself with a bare sleep, and the
    streamer's final flush of the in-progress minute never ran.
    """
    try:
        await asyncio.wait_for(stopping.wait(), timeout=millis / 1000)
    except TimeoutError:
        pass


async def sleep_or_stop(stopping: asyncio.Event, seconds: int) -> None:
    await sleep_millis_or_stop(stopping, seconds * 1000)


async def resilient_loop(
    name: str,
    stopping: asyncio.Event,
    body: Body,
    interval_seconds: int,
) -> None:
    """Run `body` every interval until stopped, absorbing every failure.

    Each iteration gets a fresh traceparent, so one tick's log lines can be
    grepped out on their own.
    """
    consecutive_failures = 0

    while not stopping.is_set():
        set_current(new_traceparent())
        try:
            await body()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  no dependency failure kills a loop
            consecutive_failures += 1
            backoff = min(interval_seconds * consecutive_failures, MAX_BACKOFF_SECONDS)
            log.warning(
                "loop iteration failed, backing off",
                extra={
                    "loop": name,
                    "consecutive_failures": consecutive_failures,
                    "backoff_s": backoff,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            await sleep_or_stop(stopping, backoff)
            continue

        if consecutive_failures:
            log.info(
                "loop recovered",
                extra={"loop": name, "after_failures": consecutive_failures},
            )
            consecutive_failures = 0

        await sleep_or_stop(stopping, interval_seconds)


def _heartbeat_body(role: str, instance: str | None, ttl_seconds: int) -> Body:
    async def body() -> None:
        client = await open_client()
        await beat(client, role, ttl_seconds=ttl_seconds, instance=instance)

    return body


LoopFactory = Callable[[asyncio.Event], Awaitable[None]]


async def run(
    role: str,
    tick: Body | None = None,
    loops: tuple[LoopFactory, ...] = (),
    stopping: asyncio.Event | None = None,
    *,
    instance: str | None = None,
) -> None:
    """Run the process: heartbeat plus any extra loops, until SIGTERM.

    `tick` runs alongside the heartbeat on the heartbeat's cadence; `loops` are
    independent coroutines that receive the stopping event and own their own
    pacing.

    `stopping` can be supplied by the caller when something built *before* this
    function is reached also has to wake on shutdown -- the streamer's tick
    source paces itself and has to be interruptible, and it is constructed
    first.

    `role` is a *kind* and is checked against ROLES. It used to be an unvalidated
    string on its way to `beat`, so a typo wrote a heartbeat under a key no probe
    reads and no metric enumerates, and nothing failed anywhere -- the process
    looked healthy from the inside and absent from the outside. Raising here is
    safe with respect to the rule that nothing before this function can log,
    because both entrypoints call `configure()` before reaching it, deliberately
    and with the reason in a comment.

    `instance` is which process of that kind this is, for the kinds that have more
    than one. It has to reach `beat`, not only the caller's own publishing: the
    probe resolves one instance and reads the heartbeat *and* the stream status
    under it, so a per-instance status beside a bare-kind heartbeat is a process
    that is running and reports as never started. Keyword-only, so `run("worker")`
    and the existing streamer call are unchanged.
    """
    if role not in ROLES:
        raise ValueError(f"role {role!r} is not a process kind; expected one of {', '.join(ROLES)}")
    configure()
    settings = get_settings()
    interval = settings.heartbeat_interval_seconds
    ttl = interval * settings.heartbeat_stale_factor

    if stopping is None:
        stopping = asyncio.Event()
    install_signal_handlers(stopping)

    heartbeat = _heartbeat_body(role, instance, ttl)

    async def heartbeat_and_tick() -> None:
        await heartbeat()
        if tick is not None:
            await tick()

    log.info(
        "process started",
        extra={
            "role": role,
            "instance": instance,
            "heartbeat_interval_s": interval,
            "extra_loops": len(loops),
        },
    )

    try:
        # gather rather than TaskGroup: TaskGroup cancels every sibling on the
        # first exception, and each loop here is already responsible for
        # absorbing its own failures. A loop that still escapes is a bug worth
        # surfacing, but not worth taking the heartbeat down with it.
        await asyncio.gather(
            resilient_loop("heartbeat", stopping, heartbeat_and_tick, interval),
            *(factory(stopping) for factory in loops),
        )
    finally:
        stopping.set()
        await close_client()
        log.info("process stopped", extra={"role": role, "instance": instance})
