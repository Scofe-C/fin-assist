"""streamer -- one process per feed, each writing lp:* for its own instruments.

Three loops:

  heartbeat   the process is alive; also publishes stream:status:{instance}
  ingest      drains the tick source into Redis and the bar accumulator
  flush       writes minute bars whose minute has ended

The single-writer clause (Block 01 section 4) used to be a property of this
process existing, and it is not any more: there is one of these per feed. What
replaced it is narrower and has to be said exactly, because two things depend
on it. The rule is one writer **per instrument**, and its owner is
`instrument_alias`: a stream src claims a disjoint set of instrument ids, so no
`lp:` key and no `minute_bar` row is ever touched by two processes. That is a
property of the seed rather than of the code, so it is asserted by a test
(tests/contract/test_instrument_aliases.py) rather than trusted.

What the narrower rule still buys is what the old one bought. The CAS in
store.lastprice only has to defend against the source itself delivering out of
order, and `store.bars`' column-wise merge only has to merge one feed's writes
across a restart -- neither has to reason about two providers reporting the same
trade, which is a sum and not a merge.

Concretely: with two feeds aliased to overlapping instruments, `volume` and
`tick_count` would be added together and `src` would name whichever process
wrote last, so the row would describe neither feed. That is why replay is not
default-on beside a live feed -- fixtures/ticks/dev.jsonl covers every
instrument both live feeds cover.

The ingest loop is a loop and not a one-shot for a reason that is currently
invisible and will not stay that way. A one-shot replay ends and the loop
idles; a websocket ends when the connection drops, and going round again *is*
the reconnect. Writing it as a loop now means Unit 4 adds a source, not a
lifecycle.

    python -m app.services.streamer
"""

from __future__ import annotations

import asyncio

from app.health import stream_status
from app.logging_setup import configure, get_logger
from app.services import _runloop
from app.services.ingest_stream import TickPipeline
from app.services.stream_sources import build_source
from app.settings import MissingSecretError, get_settings
from app.store.db import close_pool, open_pool
from app.store.redis import get_client

log = get_logger(__name__)


def ingest_body(pipeline: TickPipeline, source, stopping: asyncio.Event):
    """One pass over the source. Public so a test can drive the decision below
    without waiting out resilient_loop's interval."""

    async def body() -> None:
        await pipeline.consume(source, stopping)
        if stopping.is_set():
            return
        if not source.reconnects:
            # A finite source finishing is success. Idling keeps the process
            # up so the rest of the stack still has a healthy streamer, rather
            # than replaying the same file forever or exiting and letting
            # compose restart it in a loop.
            #
            # This asks `reconnects`, not `expects_continuous_ticks`. They are
            # not the same question, and a session-based feed answers them
            # differently: a Finnhub socket that drops at 21:00 must be
            # redialled even though its silence is not a fault.
            log.info("tick source exhausted; idling", extra={"source": source.name})
            await stopping.wait()

    return body


def _ingest_loop(pipeline: TickPipeline, source, stopping: asyncio.Event):
    # Interval only applies after the body returns without idling, i.e. a
    # reconnecting source whose connection ended. Redialling a second later is
    # the right cadence; resilient_loop widens it on repeated failure.
    return _runloop.resilient_loop("ingest", stopping, ingest_body(pipeline, source, stopping), 1)


def _flush_loop(pipeline: TickPipeline, stopping: asyncio.Event):
    interval = get_settings().stream_flush_interval_seconds

    async def body() -> None:
        await pipeline.flush()

    return _runloop.resilient_loop("flush", stopping, body, interval)


async def main() -> None:
    # _runloop.run() configures logging too, but only once it is reached.
    # Everything below happens first, including the line that says which feed
    # was loaded -- and an unconfigured root logger drops INFO silently, so
    # that line would simply not exist. A startup log that vanishes because of
    # where the setup call sits is an unpleasant thing to debug.
    configure()
    settings = get_settings()
    # Derived, not configured: see health.stream_status.instance_of. This is the
    # only thing that decides which Redis keys this process owns, and it is the
    # same setting that decides which feed it opens, so the two cannot disagree.
    instance = stream_status.instance_of(settings.stream_source)

    # Created here rather than inside run(): the source paces itself between
    # ticks, and that wait has to wake on shutdown like every other one. A
    # bare sleep there put a floor under shutdown time, the container's grace
    # period ran out, and SIGTERM became SIGKILL -- so the final flush of the
    # in-progress minute never happened and the process never logged that it
    # stopped. Nothing about that failure points at a sleep in a replay file
    # reader.
    stopping = asyncio.Event()

    async def sleeper(millis: int) -> None:
        await _runloop.sleep_millis_or_stop(stopping, millis)

    try:
        source = build_source(
            settings.stream_source,
            settings.stream_replay_path,
            settings.stream_replay_mode,
            sleeper=sleeper,
            # A websocket source needs this for the same reason the replay source
            # needs the sleeper: every wait in this process has to wake on
            # shutdown, and recv() is a wait that can last minutes.
            stopping=stopping,
        )
    except MissingSecretError as exc:
        # A named exit rather than a traceback, because this is now the ordinary
        # failure on a fresh clone: the equities feed needs FINNHUB_API_KEY and
        # the default stack starts it. `restart: unless-stopped` then loops the
        # process, so whatever it says on the way out it says repeatedly -- a
        # JSON record with a trace_id is greppable through scripts/logs.py and a
        # bare traceback on stderr is not.
        #
        # Exit 2 and not 1: this is a configuration error, the same code the
        # probe uses for a usage error, and it can never be fixed by retrying.
        log.error(
            "streamer cannot start",
            extra={"instance": instance, "error": f"{type(exc).__name__}: {exc}"},
        )
        raise SystemExit(2) from exc
    pipeline = TickPipeline(
        source_name=source.name,
        expects_ticks=source.expects_continuous_ticks,
    )

    await open_pool()
    try:
        # Up front and forced: the first ticks arrive within milliseconds of
        # the source starting, and every one of them would be counted as an
        # unknown instrument until the first scheduled refresh.
        await pipeline.refresh_instruments(force=True)
        log.info(
            "streamer starting",
            extra={
                "instance": instance,
                "source": source.name,
                "expects_ticks": source.expects_continuous_ticks,
                # Every active instrument, not this feed's subscription -- the
                # pipeline resolves ids for ticks from any source. The real
                # per-provider count is on stream_sources' own starting line.
                "instruments": pipeline.instrument_count,
            },
        )

        ttl = settings.heartbeat_interval_seconds * settings.heartbeat_stale_factor

        async def publish_status() -> None:
            await stream_status.publish(get_client(), pipeline.status(), ttl, instance=instance)

        await _runloop.run(
            "streamer",
            instance=instance,
            tick=publish_status,
            loops=(
                lambda ev: _ingest_loop(pipeline, source, ev),
                lambda ev: _flush_loop(pipeline, ev),
            ),
            stopping=stopping,
        )
    finally:
        # The in-progress minute would otherwise be lost on every restart.
        try:
            await pipeline.flush_final()
        except Exception as exc:  # noqa: BLE001  shutdown must not raise
            log.warning("final flush failed", extra={"error": f"{type(exc).__name__}: {exc}"})
        await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
