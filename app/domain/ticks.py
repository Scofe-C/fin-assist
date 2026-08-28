"""Ticks, the last-price ordering rule, and minute-bar aggregation. Zero I/O.

Three things live here, and all three are here rather than next to Redis or
Postgres because they are decisions, not plumbing:

  1. What a tick is, and what makes one invalid.
  2. Which of two ticks is newer -- the rule the Redis CAS enforces.
  3. How ticks fold into OHLCV minute bars.

Point 2 is the one worth reading twice. It is implemented once in Python and
once in Lua (app/store/lastprice.py), because Redis has no equivalent of a
Postgres WHERE guard and the comparison has to run inside the server to be
atomic. Two implementations of one rule is exactly the shape that silently
diverges, so a contract test drives both over the same case table and asserts
they agree; the case table is the specification.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

# A source that gives us no sequence number gets this. It sorts below every
# real sequence number, so a tick carrying no seq can never displace one that
# does at the same timestamp.
#
# Not None: this value is compared inside a Lua script, where nil comparisons
# are a runtime error rather than a false. Choosing the sentinel here, in the
# rule's own module, keeps Python and Lua reading from the same definition.
NO_SEQ = -1

# What the last-price guard did with a tick. A closed three, and the split between
# the two refusals decides whether the bar accumulator sees it: see `verdict`.
STORED = "stored"
OUT_OF_ORDER = "out_of_order"
DUPLICATE = "duplicate"
TICK_VERDICTS = (STORED, OUT_OF_ORDER, DUPLICATE)

MINUTE = timedelta(minutes=1)


class InvalidTickError(ValueError):
    """A tick that must not enter the pipeline.

    Rejecting at the boundary matters more than usual here: AkShare-class
    sources do not raise, they silently return wrong data (Block 01 section 5).
    A price of 0 or a naive timestamp is that failure mode arriving, and if it
    gets past this point it becomes a stored fact indistinguishable from a
    real one.
    """


@dataclass(frozen=True, slots=True)
class Tick:
    instrument_id: int
    price: Decimal
    as_of: datetime
    src: str
    seq: int = NO_SEQ
    volume: Decimal | None = None

    def __post_init__(self) -> None:
        if self.as_of.tzinfo is None:
            raise InvalidTickError(f"as_of must be tz-aware: {self.as_of!r}")
        if not self.price.is_finite() or self.price <= 0:
            raise InvalidTickError(f"price must be finite and positive: {self.price!r}")
        if self.volume is not None and (not self.volume.is_finite() or self.volume < 0):
            raise InvalidTickError(f"volume must be finite and non-negative: {self.volume!r}")
        if not self.src:
            raise InvalidTickError("src must not be empty")

    @property
    def as_of_ms(self) -> int:
        return to_epoch_ms(self.as_of)

    @property
    def bucket(self) -> datetime:
        return minute_bucket(self.as_of)


def to_epoch_ms(moment: datetime) -> int:
    """Epoch milliseconds, the wire form of a timestamp for the CAS guard.

    The stored last price keeps its timestamp as an integer rather than as
    RFC3339 text, and that is a correctness decision, not a compactness one.
    Lua cannot parse dates, so a text timestamp would have to be compared
    lexicographically -- which is only equivalent to comparing instants when
    every producer emits a byte-identical format. Across two providers that is
    never true: one sends '...:01Z', another '...:01.250000+00:00', and
    '2026-08-05T14:23:01.250000+00:00' < '2026-08-05T14:23:01Z' as a string
    while being *later* as an instant. Integers have no such trap.

    Resolution is milliseconds; anything finer is truncated. Both providers
    v1 targets report milliseconds, so the loss only arises for timestamps
    built from the local clock.
    """
    if moment.tzinfo is None:
        raise InvalidTickError(f"refusing to convert a naive datetime: {moment!r}")
    return int(moment.timestamp() * 1000)


def from_epoch_ms(millis: int) -> datetime:
    return datetime.fromtimestamp(millis / 1000, tz=UTC)


def minute_bucket(moment: datetime) -> datetime:
    """Floor to the start of the containing UTC minute."""
    if moment.tzinfo is None:
        raise InvalidTickError(f"refusing to bucket a naive datetime: {moment!r}")
    utc = moment.astimezone(UTC)
    return utc.replace(second=0, microsecond=0)


@dataclass(frozen=True, slots=True)
class Point:
    """The ordering-relevant part of a stored last price."""

    as_of_ms: int
    seq: int = NO_SEQ


def supersedes(candidate: Point, stored: Point | None) -> bool:
    """Should `candidate` replace `stored` as the last price?

    Newer timestamp wins. On an identical timestamp the higher sequence number
    wins, which is what keeps a burst of same-millisecond crypto trades in
    order. An exactly equal (timestamp, seq) is rejected, so redelivering a
    tick after a reconnect is a no-op rather than a rewrite.

    Two ticks that both carry NO_SEQ are the exception, and it took a second
    provider to expose why. NO_SEQ means the provider gave no ordering
    information; it is a marker for absent, not a sequence number that happens
    to be -1. Comparing it as a value made "we do not know the order of these
    two" indistinguishable from "these are the same tick", and every provider
    without sequence numbers pays for it: Finnhub sends 80% of its trades
    sharing a millisecond with another, all of them NO_SEQ, so -1 > -1 was
    false and 85% of real trades were rejected. Rejected ticks never reach the
    bar accumulator, so minute_bar volume and tick_count were understated by
    the same proportion.

    The rule that replaces it: an unknown sequence cannot establish
    duplication, so it must not be used to discard. The cost is that a
    reconnect redelivering trades inside one millisecond double-counts them,
    which is a far smaller error than dropping four fifths of the feed.

    Deliberately unchanged: NO_SEQ against a real sequence at the same instant
    still loses. That case only arises when two providers feed one instrument,
    which is an open question of its own, and the conservative answer keeps
    the more informative record.

    Rejection is not an error. Out-of-order delivery is normal on a reconnect,
    and the count of rejections is a data-quality signal worth exporting -- it
    is the guard doing its job, visible.
    """
    return verdict(candidate, stored) == STORED


def verdict(candidate: Point, stored: Point | None) -> str:
    """One of `TICK_VERDICTS`: what happens to this tick at the last-price guard.

    `supersedes` is this function asked a yes/no question, so there is one rule
    rather than two that can disagree.

    The split between the two refusals is what lets the bar accumulator take a
    tick the last price will not. **A distinct trade that arrived out of order is
    still a trade**, and its high, low, count and quantity belong in its minute --
    measured at 20% of the equities feed when they did not. A provable duplicate
    is not, and folding one in would inflate `tick_count` past what happened.

    Provable is the whole distinction. Only an identical `(as_of_ms, seq)` proves
    it, and that needs a real sequence number on both sides: `NO_SEQ` marks an
    absent ordering, so two unsequenced ticks in one millisecond cannot be shown
    to be the same tick and are not called duplicates here either. `NO_SEQ`
    against a real sequence at the same instant is refused but **not** proven --
    it only arises when two providers feed one instrument, and the conservative
    answer keeps the more informative record without claiming the trade did not
    happen.
    """
    if stored is None:
        return STORED
    if candidate.as_of_ms != stored.as_of_ms:
        return STORED if candidate.as_of_ms > stored.as_of_ms else OUT_OF_ORDER
    if candidate.seq == NO_SEQ and stored.seq == NO_SEQ:
        return STORED
    if candidate.seq > stored.seq:
        return STORED
    if candidate.seq == stored.seq and candidate.seq != NO_SEQ:
        return DUPLICATE
    return OUT_OF_ORDER


@dataclass(frozen=True, slots=True)
class MinuteBar:
    instrument_id: int
    bucket: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None
    tick_count: int
    src: str


@dataclass
class _OpenBar:
    instrument_id: int
    bucket: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_count: int
    src: str
    volume: Decimal | None
    volume_complete: bool
    # The instants `open` and `close` came from. Needed because ticks no longer
    # arrive in order: the last-price guard rejects a straggler and the bar takes
    # it anyway, so "most recent tick folded in" and "most recent tick received"
    # stopped being the same sentence.
    open_ms: int
    close_ms: int

    def add(self, tick: Tick) -> None:
        # Order-independent, and the reason a straggler can be folded in at all:
        # a trade that happened belongs in its minute's high, low, count and
        # volume however late it arrives.
        self.high = max(self.high, tick.price)
        self.low = min(self.low, tick.price)
        self.tick_count += 1
        at = tick.as_of_ms
        if at < self.open_ms:
            # An earlier trade than the one that opened this bucket. Before
            # stragglers were folded in this could not happen -- the guard
            # admitted only monotonic ticks -- so `open` was set once and never
            # revisited. It is now the earliest by timestamp, not the first
            # received.
            self.open = tick.price
            self.open_ms = at
        if at >= self.close_ms:
            self.close = tick.price
            self.close_ms = at
            # src tracks close, because they answer the same question: both
            # describe the most recent tick folded in. It used to be set once
            # when the bucket opened and never updated, which made this layer
            # say "first provider" while the database upsert said "last
            # provider" -- two opposite rules for one field, in the two places
            # that both produce it, and neither of them written down.
            self.src = tick.src
        if tick.volume is None:
            # One tick without volume makes the bar's total unknowable, and an
            # unknown total must not be reported as a partial sum -- that would
            # be a number a reader has no way to distrust.
            self.volume_complete = False
        elif self.volume_complete:
            self.volume = (self.volume or Decimal(0)) + tick.volume

    def freeze(self) -> MinuteBar:
        return MinuteBar(
            instrument_id=self.instrument_id,
            bucket=self.bucket,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume if self.volume_complete else None,
            tick_count=self.tick_count,
            src=self.src,
        )


class MinuteBarAccumulator:
    """Folds ticks into per-minute OHLCV bars, one bar per instrument-minute.

    `minute_bar.high` is what the alert sustain check reads (Block 01 section
    3): "held below the threshold for 60 seconds" means the window's high
    stayed below it, and reading last price alone cannot see an intra-minute
    recovery. So `high` and `low` are the fields that have to be exactly
    right, and they are the only two that survive an out-of-order tick
    unharmed.
    """

    def __init__(self) -> None:
        self._open: dict[tuple[int, datetime], _OpenBar] = {}
        # Buckets at or below this are already emitted; a tick landing there
        # arrived after its bar was closed.
        self._closed_through: datetime | None = None
        self.late_ticks = 0

    def add(self, tick: Tick) -> bool:
        """Fold a tick in. False means it belonged to an already-closed bucket.

        A late tick is dropped rather than reopened. Reopening would emit a
        second bar for a bucket already written, and the database merge would
        then take the late tick's price as the bar's close -- moving a closed
        bar's close *backwards* in time. Dropping loses one tick from a
        historical bar; reopening corrupts it. The count is published.
        """
        bucket = tick.bucket
        if self._closed_through is not None and bucket <= self._closed_through:
            self.late_ticks += 1
            return False

        key = (tick.instrument_id, bucket)
        existing = self._open.get(key)
        if existing is None:
            self._open[key] = _OpenBar(
                instrument_id=tick.instrument_id,
                bucket=bucket,
                open=tick.price,
                high=tick.price,
                low=tick.price,
                close=tick.price,
                tick_count=1,
                src=tick.src,
                volume=tick.volume,
                volume_complete=tick.volume is not None,
                open_ms=tick.as_of_ms,
                close_ms=tick.as_of_ms,
            )
        else:
            existing.add(tick)
        return True

    def close_through(self, now: datetime) -> list[MinuteBar]:
        """Emit every bar whose minute has fully elapsed as of `now`.

        The current minute is left open: emitting it would write a bar that is
        still being built, and the next flush would have to merge into it.
        """
        boundary = minute_bucket(now)
        ready = [key for key in self._open if key[1] < boundary]
        bars = [self._open.pop(key).freeze() for key in sorted(ready, key=lambda k: (k[1], k[0]))]
        last_closed = boundary - MINUTE
        if self._closed_through is None or last_closed > self._closed_through:
            self._closed_through = last_closed
        return bars

    def flush_all(self) -> list[MinuteBar]:
        """Emit everything, including the in-progress minute. Shutdown only."""
        keys = sorted(self._open, key=lambda k: (k[1], k[0]))
        bars = [self._open.pop(key).freeze() for key in keys]
        if bars:
            newest = max(bar.bucket for bar in bars)
            if self._closed_through is None or newest > self._closed_through:
                self._closed_through = newest
        return bars

    @property
    def open_bars(self) -> int:
        return len(self._open)


def fold(ticks: Iterable[Tick]) -> list[MinuteBar]:
    """Aggregate a finite tick sequence into complete bars. Test/backfill helper."""
    acc = MinuteBarAccumulator()
    for tick in ticks:
        acc.add(tick)
    return acc.flush_all()
