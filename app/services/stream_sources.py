"""Where ticks come from.

Unit 3 ships one source: replay from a recorded file. The Finnhub and Binance
websocket clients are Unit 4, alongside the provider protocols, and their
fixtures have to be *captured* from the live endpoints rather than written
from the published schema -- a hand-authored fixture only proves the decoder
matches what we believed the format was. So this module's file format is our
own neutral tick record, and provider frame decoding is not modelled here at
all yet.

The seam is a bare async iterator plus three facts about the source. There is
no base class and no registry: a Protocol this small is enough for the one
thing the pipeline needs to do, and the shape of a websocket client is not
known well enough yet to abstract over honestly.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol, runtime_checkable

from app.domain.money import parse
from app.domain.ticks import NO_SEQ, InvalidTickError, Tick
from app.logging_setup import get_logger
from app.providers.base import Connect, QuoteProvider, stream_quotes
from app.settings import get_settings
from app.store import instruments as instrument_store
from app.store.db import connection

log = get_logger(__name__)

# A recorded gap longer than this is not slept out in full. Fixtures contain
# overnight gaps, and honouring one literally would stall the stream for
# hours; it would also stretch shutdown, since the process can only notice
# SIGTERM between ticks.
MAX_GAP_MS = 2000

Sleeper = Callable[[int], Awaitable[None]]


async def _default_sleeper(millis: int) -> None:
    await asyncio.sleep(millis / 1000)


@runtime_checkable
class TickSource(Protocol):
    """Two independent facts about a source, plus its name.

    They were one flag until Unit 4, and the two meanings only agreed by
    accident on the sources that existed then:

      expects_continuous_ticks   health. Is silence a fault? The probe reads
                                 this through TickPipeline.expects_ticks.
      reconnects                 lifecycle. When the iterator returns without
                                 the process stopping, go round again?

    A websocket to a market that closes needs False for the first (silence at
    16:00 ET is correct) and True for the second (a dropped socket must be
    redialled). One flag cannot hold both, and collapsing them means a feed that
    reconnects loudly or one that goes quiet forever while reporting itself
    healthy. False is a floor rather than the answer: `market_clock` can now say
    when the venue is open, and silence inside a session is a fault.
    """

    name: str
    expects_continuous_ticks: bool
    reconnects: bool

    def __aiter__(self) -> AsyncIterator[Tick]: ...


class MalformedTickRecordError(ValueError):
    """A line in a replay file is not a tick. Names the file and line number."""


def parse_record(record: dict[str, object]) -> Tick:
    """One JSON object -> one Tick.

    Prices arrive as strings, never as JSON numbers. A price that goes through
    a JSON number has already been through a float by the time anything reads
    it, and the damage is invisible: 189.42 comes back as 189.42000000000002
    only sometimes, depending on the value. Keeping it a string means the
    Decimal is built from the digits that were recorded.
    """
    try:
        volume = record.get("volume")
        return Tick(
            instrument_id=int(record["instrument_id"]),  # type: ignore[arg-type]
            price=parse(str(record["price"])),
            as_of=datetime.fromisoformat(str(record["as_of"])),
            src=str(record["src"]),
            seq=int(record["seq"]) if record.get("seq") is not None else NO_SEQ,  # type: ignore[arg-type]
            volume=parse(str(volume)) if volume is not None else None,
        )
    except (KeyError, TypeError, ValueError, InvalidTickError) as exc:
        raise MalformedTickRecordError(f"{type(exc).__name__}: {exc}") from exc


def load_records(path: Path) -> list[Tick]:
    """Read a whole replay file up front, in file order.

    Eagerly, so a malformed line fails at startup with a filename and line
    number rather than three minutes into a replay.

    Deliberately *not* sorted by timestamp. Sorting was the first version and
    it was wrong: out-of-order delivery is the exact condition the CAS exists
    to survive, so a replay that quietly reorders its input can never
    reproduce it. A recording plays back what was recorded, including the
    parts that were not in order.
    """
    ticks: list[Tick] = []
    with path.open(encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            try:
                ticks.append(parse_record(json.loads(text)))
            except (json.JSONDecodeError, MalformedTickRecordError) as exc:
                raise MalformedTickRecordError(f"{path}:{lineno}: {exc}") from exc
    if not ticks:
        raise MalformedTickRecordError(f"{path}: contains no tick records")
    return ticks


class ReplayTickSource:
    """Replays a recorded tick file. Two modes, and the difference matters.

      once   emit every tick as fast as it can, keeping the recorded
             timestamps, then stop. Deterministic, so tests can assert exact
             bars. Finishing is a normal end, not a fault, so this source
             makes no continuity promise.

      live   shift the recording so its first tick lands now, sleep the
             recorded gaps, and start over at the end. This is a dev stand-in
             for a real feed, and it does promise continuity -- if it goes
             quiet, something is wrong, and the probe should say so.

    Rebasing is what makes `live` usable rather than a curiosity. Without it
    every replayed tick carries a timestamp from whenever the file was
    recorded, so the last price is stale the instant it is written and the
    alert side would see nothing but INSUFFICIENT_DATA. It is also what lets
    the file loop at all: a second pass with the original timestamps would be
    entirely older than the first pass, and the CAS would reject every tick of
    it -- correctly, and uselessly.
    """

    def __init__(
        self,
        path: Path,
        *,
        mode: str = "once",
        sleeper: Sleeper | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if mode not in ("once", "live"):
            raise ValueError(f"unknown replay mode {mode!r}; expected 'once' or 'live'")
        self.path = path
        self.mode = mode
        self.name = f"replay:{path.name}"
        self.expects_continuous_ticks = mode == "live"
        # Neither mode reconnects: `once` ending is the end, and `live` loops
        # internally and never returns at all. A file is not a connection.
        self.reconnects = False
        # Marked here rather than in `_at`, and the first attempt got that wrong.
        #
        # `_at` is where a `live` pass fabricates the timestamp, so restamping the
        # origin there looked like the same act. But `once` mode deliberately keeps the
        # recorded timestamps and never calls `_at` at all -- so a fixture captured from
        # Finnhub replayed in `once` mode reached Redis as `finnhub_ws`, which
        # `MARKET_SOURCES` would pass. Found by a test asserting the quieter mode.
        #
        # What is synthetic about these ticks is that they came out of a file, which is
        # true in both modes and true at load. Doing it here makes it structural: a mode
        # added later inherits it instead of having to remember.
        self._ticks = [_from_recording(tick) for tick in load_records(path)]
        self._sleep = sleeper or _default_sleeper
        self._now = now or (lambda: datetime.now(UTC))

    def __len__(self) -> int:
        return len(self._ticks)

    async def __aiter__(self) -> AsyncIterator[Tick]:
        if self.mode == "once":
            for tick in self._ticks:
                yield tick
            return

        while True:
            # Rebased once per pass, then advanced by the *clamped* gaps
            # rather than by each tick's original distance from the first.
            #
            # The first version shifted every tick by one fixed offset, and
            # that is wrong as soon as any gap is clamped: the emitted
            # timestamps advance by the recording's full span while the clock
            # advances by the clamped span, so ticks come out dated in the
            # future. Future-dated is not a cosmetic problem -- the CAS keeps
            # the highest timestamp it has seen, so one future tick rejects
            # every real one until the key's TTL runs out. That is exactly
            # what it did: accepted 0, rejected 14.
            emitted = self._now()
            previous: datetime | None = None
            for tick in self._ticks:
                if previous is not None:
                    gap_ms = int((tick.as_of - previous).total_seconds() * 1000)
                    # Clamped, but not floored at zero. A negative gap is a
                    # recorded out-of-order frame, and preserving it is the
                    # whole reason the file is not sorted -- the sleep floors
                    # at zero, the timestamp does not.
                    step_ms = min(gap_ms, MAX_GAP_MS)
                    emitted += timedelta(milliseconds=step_ms)
                    await self._sleep(max(step_ms, 0))
                previous = tick.as_of
                yield _at(tick, emitted)


# What a replayed tick's `src` becomes. A fixture states its own `src` and a recording
# captured from a live endpoint states the real provider's name, so replaying one would
# put `finnhub_ws` into Redis for a price being emitted onto a clock it never saw.
#
# Applied at load rather than at emit, so both replay modes are covered by
# construction. See `ReplayTickSource.__init__` for why the emit-time placement was
# wrong: `once` mode keeps the recorded timestamps and never reaches `_at`.
REPLAYED_PREFIX = "replay:"


def replayed_src(src: str) -> str:
    """`src` as it should be recorded for a tick that came out of a file.

    Idempotent, so a fixture already declaring `replay` or `replay:x` is not prefixed
    twice. The original name is kept after the prefix rather than discarded: which
    recording a price came from is worth having in the log, and
    `domain/types.MARKET_SOURCES` is an allowlist, so the composed name is refused
    without anyone having to enumerate it.
    """
    if src.startswith(REPLAYED_PREFIX) or src == "replay":
        return src
    return f"{REPLAYED_PREFIX}{src}"


def _from_recording(tick: Tick) -> Tick:
    """One recorded tick, re-labelled with where it actually came from.

    A fixture declares its own `src` and a recording captured from a live endpoint
    declares the real provider's name. That claim is true about the *data* and false
    about this tick, which is being emitted by a file reader.
    """
    if tick.src == replayed_src(tick.src):
        return tick
    return Tick(
        instrument_id=tick.instrument_id,
        price=tick.price,
        as_of=tick.as_of,
        src=replayed_src(tick.src),
        seq=tick.seq,
        volume=tick.volume,
    )


def _at(tick: Tick, as_of: datetime) -> Tick:
    return Tick(
        instrument_id=tick.instrument_id,
        price=tick.price,
        as_of=as_of,
        src=tick.src,
        seq=tick.seq,
        volume=tick.volume,
    )


class NullTickSource:
    """No ticks, ever. The default, so the streamer runs before a feed exists.

    Not an empty special case bolted onto the pipeline: making "no source" a
    source keeps the streamer's wiring identical in every configuration, and
    the alternative -- `if source is None` sprinkled through the loops -- is
    where the configurations quietly stop matching.
    """

    name = "none"
    expects_continuous_ticks = False
    reconnects = False

    async def __aiter__(self) -> AsyncIterator[Tick]:
        return
        yield  # pragma: no cover  - makes this an async generator


class QuoteSourceAdapter:
    """A QuoteProvider, seen as a TickSource.

    This is the whole of the provider-to-pipeline seam, and it exists so that
    decoders never touch the database. A provider speaks provider symbols; the
    pipeline speaks instrument ids; instrument_alias is the translation, and it
    lives on exactly one side of the line.

    The alias table is also the subscription list. Asking it what to subscribe
    to, rather than reading a second setting, makes "subscribed but unmapped"
    unrepresentable -- otherwise that misconfiguration arrives as a healthy
    stream of ticks that are all counted as unknown instruments.

    Aliases are read once per connection, not on a timer. Adding an instrument
    therefore takes effect on the next reconnect rather than within the minute.
    That is a real limitation and a deliberate one: picking up a new symbol
    mid-connection means re-sending subscribe frames and reasoning about
    partial subscription state, and no part of the walking skeleton needs it.
    """

    def __init__(
        self,
        provider: QuoteProvider,
        *,
        stopping: asyncio.Event,
        connect: Connect | None = None,
    ) -> None:
        self.provider = provider
        self.name = provider.name
        # Health: inherited from the feed. Silence from a market that closes is
        # not a fault; silence while it is open is one nothing checks yet.
        self.expects_continuous_ticks = provider.expects_continuous_ticks
        # Lifecycle: always. Every websocket ends eventually, and going round
        # again is the reconnect. This is the flag that idles a replay file and
        # must never idle a socket.
        self.reconnects = True
        self.unknown_symbols = 0
        self.invalid_ticks = 0
        self._stopping = stopping
        self._connect = connect

    async def _aliases(self) -> dict[str, int]:
        async with connection() as conn:
            return await instrument_store.aliases_for(conn, self.provider.name)

    async def __aiter__(self) -> AsyncIterator[Tick]:
        aliases = await self._aliases()
        if not aliases:
            # Refuse rather than open a socket with no subscriptions. A
            # connection carrying nothing looks exactly like a quiet market,
            # and the probe would report a healthy feed for a stream that can
            # never deliver anything.
            log.error(
                "no instrument_alias rows; not connecting",
                extra={"provider": self.provider.name},
            )
            return

        log.info(
            "provider stream starting",
            extra={"provider": self.provider.name, "symbols": len(aliases)},
        )

        async for quote in stream_quotes(
            self.provider,
            sorted(aliases),
            stopping=self._stopping,
            connect=self._connect,
        ):
            instrument_id = aliases.get(quote.provider_symbol)
            if instrument_id is None:
                # Subscribed to what the table lists, so this means the feed
                # sent something we did not ask for. Counted, never guessed at.
                self.unknown_symbols += 1
                continue

            try:
                yield Tick(
                    instrument_id=instrument_id,
                    price=quote.price,
                    as_of=quote.as_of,
                    src=self.provider.name,
                    seq=quote.seq,
                    volume=quote.volume,
                )
            except InvalidTickError as exc:
                # A decodable frame can still be an impossible tick -- a
                # non-positive price, say. Dropping the connection over one
                # would take down a feed that is otherwise fine.
                self.invalid_ticks += 1
                if self.invalid_ticks == 1:
                    log.warning(
                        "provider sent an invalid tick, skipping",
                        extra={"provider": self.provider.name, "error": str(exc)},
                    )


def build_quote_provider(kind: str) -> QuoteProvider:
    if kind == "binance":
        from app.providers.binance import BinanceQuoteProvider

        return BinanceQuoteProvider()
    if kind == "finnhub":
        from app.providers.finnhub import FinnhubQuoteProvider

        # Fails loudly at startup naming FINNHUB_API_KEY, rather than at the
        # handshake with a 401 several layers down.
        return FinnhubQuoteProvider(token=get_settings().require_secret("finnhub_api_key"))
    raise ValueError(f"no quote provider for {kind!r}")


def build_source(
    kind: str,
    path: str,
    mode: str,
    *,
    sleeper: Sleeper | None = None,
    stopping: asyncio.Event | None = None,
) -> TickSource:
    if kind == "none":
        return NullTickSource()
    if kind == "replay":
        if not path:
            raise ValueError("STREAM_SOURCE=replay requires STREAM_REPLAY_PATH")
        return ReplayTickSource(Path(path), mode=mode, sleeper=sleeper)
    if kind in ("finnhub", "binance"):
        if stopping is None:
            # Not optional for a socket. recv() blocks until the next trade,
            # which on a quiet market is minutes, and the streamer's loops are
            # gathered rather than cancelled -- so without the stop event this
            # source would hold shutdown open until the container killed it.
            raise ValueError(f"STREAM_SOURCE={kind} requires a stopping event")
        return QuoteSourceAdapter(build_quote_provider(kind), stopping=stopping)
    raise ValueError(
        f"unknown STREAM_SOURCE {kind!r}; expected 'none', 'replay', 'finnhub' or 'binance'"
    )


__all__ = [
    "MAX_GAP_MS",
    "MalformedTickRecordError",
    "NullTickSource",
    "ReplayTickSource",
    "TickSource",
    "build_source",
    "load_records",
    "parse_record",
]
