"""The tick pipeline: source -> Redis last price -> Postgres minute bars.

One tick takes two paths with different urgencies, and keeping them separate
is the whole design (Block 01 section 3, "ingestion cadence is not evaluation
cadence"):

  last price   written immediately, guarded by the CAS. Fresher is strictly
               better; there is nothing to batch.
  minute bar   accumulated in memory and written once the minute is complete.
               A bar is only meaningful whole, and writing one row per tick
               would be a thousand writes a minute for crypto to produce the
               same nine numbers.

That split is also why a flush loop exists separately from the ingest loop. If
bars were only written when a tick arrived, an instrument that went quiet at
14:23:40 would leave its 14:23 bar unwritten until it traded again -- possibly
the next morning. The bar for a minute has to be written because the minute
ended, not because something happened.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.domain.staleness import alert_max_age_seconds
from app.domain.ticks import DUPLICATE, STORED, MinuteBarAccumulator, Tick
from app.health.stream_status import StreamStatus
from app.logging_setup import get_logger
from app.services.stream_sources import TickSource
from app.store import bars as bar_store
from app.store import instruments as instrument_store
from app.store import lastprice as lp_store
from app.store.db import connection
from app.store.redis import get_client

log = get_logger(__name__)

# EXPIRE = alert staleness threshold x this (Block 01 section 4). Longer than
# the threshold on purpose: the key has to outlive the point where a reader
# starts calling it stale, or "stale" and "absent" would be the same event and
# the UI could never show a greyed-out last known price.
TTL_FACTOR = 3

# How far ahead of our clock a tick may be stamped before we refuse it.
#
# This exists because a future-dated tick is not a transient error, it is a
# permanent one: the CAS keeps the highest timestamp it has seen, so a single
# tick from a source whose clock is an hour fast rejects every subsequent real
# tick until the key's TTL expires -- while the stored price still looks
# perfectly fresh to every reader. Dropping such ticks turns a silent freeze
# into a visible one: the counter climbs, the key ages out, and the probe goes
# unhealthy. A loud outage beats a quiet wrong number.
#
# Wide enough to absorb ordinary clock skew between us and a provider.
MAX_CLOCK_SKEW = timedelta(seconds=60)

# How often the instrument set is re-read. A newly added instrument starts
# being ingested within this long; polling one small query a minute is far
# cheaper than the alternative of restarting the streamer to pick one up.
INSTRUMENT_REFRESH = timedelta(seconds=60)


@dataclass
class Counters:
    accepted: int = 0
    # Refused the last price and **distinct**: a trade that arrived after a later
    # one. Normal, and it still reaches the bar. Sustained growth means a source is
    # emitting out of order, which is worth seeing.
    rejected: int = 0
    # Refused and **provably the same tick** -- an identical (timestamp, seq),
    # which needs a real sequence number on both sides. Its own counter because it
    # is the one refusal the bar does not take: folding it in would inflate
    # `tick_count` past what happened. Zero on a feed with no sequence numbers,
    # where duplication cannot be proven and is not claimed.
    duplicates: int = 0
    # The quantity those rejections carried, because the count alone cannot say
    # how much. A rejected tick never reaches the bar accumulator, so this is the
    # size of `minute_bar.volume`'s understatement -- measured at 41.7% of volume
    # against 31.2% of ticks on one recorded capture, which is a sample of 16 and
    # is why the running system needs to answer it.
    rejected_volume: Decimal = Decimal(0)
    # Kept apart rather than summed as zero: a provider that sends no quantity
    # makes the total unknown, and `minute_bar.volume` already goes NULL for that
    # reason. A sum that swallowed them would understate the understatement.
    rejected_volume_unknown: int = 0
    unknown_instrument: int = 0
    # Stamped too far in the future to be believable. Kept apart from
    # `rejected` on purpose: rejected is the guard working normally, this one
    # means a source's clock is wrong and someone has to go and look.
    future_dated: int = 0
    bars_written: int = 0


@dataclass
class TickPipeline:
    source_name: str
    expects_ticks: bool
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    counters: Counters = field(default_factory=Counters)

    def __post_init__(self) -> None:
        self._acc = MinuteBarAccumulator()
        self._exchanges: dict[int, str] = {}
        self._subscribed_exchanges: tuple[str, ...] = ()
        self._instruments_read_at: datetime | None = None
        self._last_tick_at: datetime | None = None

    # -- instrument set --------------------------------------------------

    async def refresh_instruments(self, *, force: bool = False) -> None:
        now = datetime.now(UTC)
        if (
            not force
            and self._instruments_read_at is not None
            and now - self._instruments_read_at < INSTRUMENT_REFRESH
        ):
            return
        async with connection() as conn:
            self._exchanges = await instrument_store.active_exchanges(conn)
            # Scoped to what this source is subscribed to, and read from
            # `aliases_for` -- the subscription list itself -- rather than from a
            # second query whose `is_active` filter could drift from it. The
            # unscoped set above is every venue in the database, which for the
            # equities feed includes CRYPTO: continuous, so `market_open` would
            # answer "in session" at 03:00 UTC and the check it exists to make
            # would never fire. Measured on a live container before this line.
            subscribed = await instrument_store.aliases_for(conn, self.source_name)
        self._subscribed_exchanges = tuple(
            sorted({self._exchanges[i] for i in subscribed.values() if i in self._exchanges})
        )
        self._instruments_read_at = now

    @property
    def instrument_count(self) -> int:
        return len(self._exchanges)

    @property
    def exchanges(self) -> tuple[str, ...]:
        """The venues this source's own subscriptions sit on, sorted and deduped.

        Empty for a source that is not a provider `src` -- a replay -- which
        `stream_status.market_open` reads as "no venue constrains this source"
        rather than as unjudgeable.
        """
        return self._subscribed_exchanges

    # -- ingest ----------------------------------------------------------

    async def ingest(self, tick: Tick) -> None:
        now = datetime.now(UTC)
        if tick.as_of - now > MAX_CLOCK_SKEW:
            self.counters.future_dated += 1
            log.warning(
                "tick stamped in the future, dropping",
                extra={
                    "instrument_id": tick.instrument_id,
                    "as_of": tick.as_of.isoformat(),
                    "ahead_s": int((tick.as_of - now).total_seconds()),
                    "src": tick.src,
                },
            )
            return

        exchange = self._exchanges.get(tick.instrument_id)
        if exchange is None:
            # Dropped rather than written: minute_bar has a foreign key to
            # instrument, so a single unknown id in a flush batch fails the
            # whole batch -- and the flush retries, so it fails it again, and
            # every legitimate bar in that batch never lands. One poison tick
            # would stop all bar writing.
            self.counters.unknown_instrument += 1
            return

        ttl = alert_max_age_seconds(exchange) * TTL_FACTOR
        outcome = await lp_store.put(get_client(), tick, ttl)

        # Arrival time, not tick.as_of: this feeds the "have we heard
        # anything lately" probe, and a source replaying old timestamps is
        # still a source that is talking to us.
        self._last_tick_at = now

        if outcome == DUPLICATE:
            # The only refusal that ends here. Not counted in `rejected` -- the
            # outcomes are a partition, and one tick in two buckets would make any
            # sum over them wrong.
            self.counters.duplicates += 1
            return
        if outcome == STORED:
            self.counters.accepted += 1
        else:
            self.counters.rejected += 1
            if tick.volume is None:
                self.counters.rejected_volume_unknown += 1
            else:
                self.counters.rejected_volume += tick.volume

        # Reached by STORED and by OUT_OF_ORDER, and that is the whole point of
        # `verdict` returning three answers instead of two. The two questions are
        # different: "should this move the last price" is no for a straggler,
        # because a price that went backwards is wrong at every reader, while "did
        # this trade happen in this minute" is yes, and its high, low, count and
        # quantity belong in the bar -- `high` most of all, since that is the field
        # the alert sustain check reads.
        #
        # Reusing one answer for the other dropped 20% of the equities feed's ticks
        # and 20.1% of its quantity, measured over five minutes in session, on a
        # feed where duplication can never be proven at all.
        #
        # The accumulator owns the late count; nothing here mirrors it. Two
        # counters for one event is two chances to be wrong about it.
        self._acc.add(tick)

    async def consume(self, source: TickSource, stopping: asyncio.Event) -> None:
        """Drain a source until it ends or the process is stopping.

        Returning is not failure. A one-shot replay ends; a websocket client
        will end when the connection drops, and the caller's backoff loop is
        what reconnects. Raising is reserved for something the loop should
        back off from.
        """
        async for tick in source:
            await self.ingest(tick)
            if stopping.is_set():
                return

    # -- flush -----------------------------------------------------------

    async def flush(self, now: datetime | None = None) -> int:
        """Write every bar whose minute has completed."""
        await self.refresh_instruments()
        bars = self._acc.close_through(now or datetime.now(UTC))
        if not bars:
            return 0
        async with connection() as conn:
            written = await bar_store.upsert_minute_bars(conn, bars)
        self.counters.bars_written += written
        log.info(
            "minute bars written",
            extra={
                "bars": written,
                "instruments": len({bar.instrument_id for bar in bars}),
                "oldest_bucket": bars[0].bucket.isoformat(),
            },
        )
        return written

    async def flush_final(self) -> int:
        """Write everything including the in-progress minute. Shutdown only.

        A partial bar is better than a lost one: it is marked partial by its
        own tick_count, and if the streamer comes back inside the same minute
        the merge in store.bars puts the two halves together.
        """
        bars = self._acc.flush_all()
        if not bars:
            return 0
        async with connection() as conn:
            written = await bar_store.upsert_minute_bars(conn, bars)
        self.counters.bars_written += written
        return written

    # -- status ----------------------------------------------------------

    def status(self) -> StreamStatus:
        return StreamStatus(
            source=self.source_name,
            expects_ticks=self.expects_ticks,
            exchanges=self.exchanges,
            started_at=self.started_at,
            last_tick_at=self._last_tick_at,
            accepted=self.counters.accepted,
            rejected=self.counters.rejected,
            duplicates=self.counters.duplicates,
            rejected_volume=self.counters.rejected_volume,
            rejected_volume_unknown=self.counters.rejected_volume_unknown,
            late=self._acc.late_ticks,
            unknown_instrument=self.counters.unknown_instrument,
            future_dated=self.counters.future_dated,
            bars_written=self.counters.bars_written,
        )
