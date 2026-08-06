"""Where ticks come from.

Unit 3 ships one source: replay from a recorded file. The Finnhub and Binance
websocket clients are Unit 4, alongside the provider protocols, and their
fixtures have to be *captured* from the live endpoints rather than written
from the published schema -- a hand-authored fixture only proves the decoder
matches what we believed the format was. So this module's file format is our
own neutral tick record, and provider frame decoding is not modelled here at
all yet.

The seam is a bare async iterator plus two facts about the source. There is no
base class and no registry: a Protocol with three members is enough for the
one thing the pipeline needs to do, and the shape of a websocket client is not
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
    name: str
    # Whether silence from this source is a fault. See health.stream_status.
    expects_continuous_ticks: bool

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
        self._ticks = load_records(path)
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

    async def __aiter__(self) -> AsyncIterator[Tick]:
        return
        yield  # pragma: no cover  - makes this an async generator


def build_source(
    kind: str,
    path: str,
    mode: str,
    *,
    sleeper: Sleeper | None = None,
) -> TickSource:
    if kind == "none":
        return NullTickSource()
    if kind == "replay":
        if not path:
            raise ValueError("STREAM_SOURCE=replay requires STREAM_REPLAY_PATH")
        return ReplayTickSource(Path(path), mode=mode, sleeper=sleeper)
    raise ValueError(f"unknown STREAM_SOURCE {kind!r}; expected 'none' or 'replay'")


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
