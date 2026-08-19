"""minute_bar and daily_bar access. Statements only, no aggregation logic.

The aggregation lives in domain.ticks; this file is the merge rule, and the
minute_bar merge rule is the interesting part. `daily_bar`'s is at the bottom
and is deliberately different.

A given (instrument, minute) can be written twice. Not by a duplicate flush --
the accumulator emits each bucket once per process lifetime -- but across a
streamer restart at 14:23:30, where the first process wrote what it had of
14:23 and the second process builds the rest of that same minute from ticks
the first never saw. The two halves are disjoint and both are real.

That rules out both of the reflexive answers:

  DO NOTHING     drops the second half. The bar keeps a `high` computed from
                 thirty seconds of data while claiming to cover sixty, and
                 nothing anywhere says so. The alert sustain check reads
                 exactly that field.
  DO UPDATE SET  (plain overwrite) drops the first half, symmetrically.

So the merge is per-column, and each column merges by what it means:

  open        keep the existing row's. The earlier writer saw the earlier
              ticks, and a bar's open is its first trade.
  close       take the incoming one, for the mirror-image reason.
  high / low  GREATEST / LEAST. Order-independent, which is what makes this
              the one part of the merge that is correct even if the two
              flushes somehow arrive out of order.
  tick_count  sum. Valid precisely because the halves are disjoint.
  volume      sum, but NULL if either side is NULL. An unknown component
              makes the total unknown; summing around it would silently
              understate, and "absent" and "zero" never share a
              representation.
  src         take the incoming one, like close and for the same reason: it
              names the provider of the most recent tick folded in, not the
              provider of the bar. In the restart case this merge exists for
              both halves carry the same value and the choice is invisible;
              across two providers it is the latest contributor, and the row
              says nothing about where `open`, `low`, `volume` or `tick_count`
              came from.

The disjointness that `tick_count` depends on is not a property of the merge.
It comes from there being exactly one writer: one streamer process holds one
accumulator over one source, so the halves it produces are separated in time.
Two streamer processes over overlapping instruments would break the premise
rather than the rule -- both feeds would report the same trades, and summing
them is double counting, not merging. Nothing enforces the single writer; it
is the same clause store.lastprice already relies on.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from psycopg import AsyncConnection

from app.domain.ticks import MinuteBar

_UPSERT = """
INSERT INTO minute_bar
    (instrument_id, bucket, open, high, low, close, volume, tick_count, src)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (instrument_id, bucket) DO UPDATE SET
    high       = GREATEST(minute_bar.high, EXCLUDED.high),
    low        = LEAST(minute_bar.low, EXCLUDED.low),
    close      = EXCLUDED.close,
    tick_count = minute_bar.tick_count + EXCLUDED.tick_count,
    volume     = CASE
                   WHEN minute_bar.volume IS NULL OR EXCLUDED.volume IS NULL THEN NULL
                   ELSE minute_bar.volume + EXCLUDED.volume
                 END,
    src        = EXCLUDED.src
"""


async def upsert_minute_bars(conn: AsyncConnection, bars: Sequence[MinuteBar]) -> int:
    """Write bars, merging with anything already stored for the same minute."""
    if not bars:
        return 0
    await conn.cursor().executemany(
        _UPSERT,
        [
            (
                bar.instrument_id,
                bar.bucket,
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
                bar.tick_count,
                bar.src,
            )
            for bar in bars
        ],
    )
    return len(bars)


async def close_before(
    conn: AsyncConnection,
    instrument_id: int,
    day: date,
    *,
    adjust_kind: str,
) -> tuple[date, Decimal] | None:
    """The most recent daily close strictly before `day`, with its date.

    The date comes back with the price because the caller has to judge how old
    the reference is, and cannot do that from a number. Returning the price
    alone would make a bar from March indistinguishable from yesterday's, which
    is exactly the failure this guards: `fetch_prev_close` dying quietly while
    alerts keep firing against whatever it last wrote.

    `adjust_kind` is a required keyword rather than a default. It is part of the
    primary key and the two values answer different questions -- a caller that
    has not decided which one it wants has not finished thinking.
    """
    cur = await conn.execute(
        """
        SELECT bar_date, close
        FROM daily_bar
        WHERE instrument_id = %s AND adjust_kind = %s AND bar_date < %s
        ORDER BY bar_date DESC
        LIMIT 1
        """,
        (instrument_id, adjust_kind, day),
    )
    row = await cur.fetchone()
    return (row["bar_date"], row["close"]) if row else None


async def last_close(
    conn: AsyncConnection,
    instrument_ids: Sequence[int],
) -> dict[int, tuple[datetime, Decimal]]:
    """The most recent minute bar's close for each instrument, with its bucket.

    The display path's fallback when Redis has no last price, and the reason the
    third display tier can exist at all. The Redis TTL is
    `alert_max_age_seconds(exchange) * 3` -- ninety seconds for crypto -- so a
    quote goes from fresh to *absent* inside two minutes of the streamer stopping.
    Without a durable source, "too old to show as current, here is the last known
    price" would have to print a price there was nothing left to print.

    Neither existing read answers this. `close_before` reads `daily_bar` and walks
    backwards by date; `day_open` is bounded to one UTC day and returns an open.

    Batched, unlike its two neighbours, because the caller values a whole
    portfolio at once and a per-instrument round trip would be one query per
    holding. `DISTINCT ON` with a matching `ORDER BY` uses the existing
    `(instrument_id, bucket DESC)` index; the alternative -- a window function
    over every bar -- would scan every partition.

    **No age bound here.** A bar from March comes back, exactly as `close_before`
    hands back a stale reference, and for the same reason: how old is too old is a
    display decision that belongs to `domain/staleness.py`, and a store function
    silently withholding a row would make "no bar" and "an old bar" arrive
    identically -- which is the distinction the fourth freshness state exists for.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (instrument_id) instrument_id, bucket, close, src
        FROM minute_bar
        WHERE instrument_id = ANY(%s)
        ORDER BY instrument_id, bucket DESC
        """,
        (list(instrument_ids),),
    )
    # `src` names the provider of the most recent tick folded into this row and says
    # nothing about where `open` or `tick_count` came from -- the column-wise merge
    # documented on the table. That is exactly the right scope here: this reader
    # quotes `close`, which is that same most-recent tick.
    return {
        row["instrument_id"]: (row["bucket"], row["close"], row["src"])
        for row in await cur.fetchall()
    }


def utc_day_start(day: date) -> datetime:
    """Midnight UTC at the start of `day`, as an aware datetime.

    Exported because two callers need the same instant and must not compute it
    twice: the range predicate below, and the evaluator measuring how late the
    first bar of the day is.

    Passing a bare `date` into a comparison against `minute_bar.bucket` would
    work and would be wrong. `bucket` is `timestamptz`, so Postgres widens the
    date using the *session* TimeZone, and the day boundary would silently move
    with whatever `TimeZone` the connection happened to inherit. The trading day
    is defined as the UTC date, so the bounds are built here and sent as
    timestamps.
    """
    return datetime.combine(day, time.min, tzinfo=UTC)


async def day_open(
    conn: AsyncConnection,
    instrument_id: int,
    day: date,
) -> tuple[datetime, Decimal] | None:
    """The `open` of the earliest minute bar on `day`, with that bar's bucket.

    The bucket comes back with the price for the same reason `close_before`
    returns its date: the caller has to decide whether this number deserves to
    be called the day's open, and cannot do that from the number. A bar at 00:00
    and a bar at 14:00 are both "the earliest bar we have"; only one of them is
    an opening price.

    ## Why this is not the read path migration 016 rejected

    016 declined to derive `prev_close` from `minute_bar`, on the grounds that
    seeding a `daily_bar` row keeps the evaluator's query identical to the one
    `fetch_prev_close` will feed, while the `minute_bar` route would be deleted
    the day the poller lands. That reasoning is about a *substitute* for a number
    the system cannot yet obtain.

    This is not a substitute. For an instrument that trades continuously there
    is no session, so the first minute bar of the UTC day is the day's open --
    not an approximation of it. A REST poller could later write today's
    `daily_bar.open` from klines and would then be a second source for the same
    figure, but it would not be a more correct one, and it would arrive whenever
    the poll runs rather than a minute into the day.

    What does not survive that argument is any exchange with a session, where
    the UTC day's first bar is not the open and only `market_clock` can say what
    is. Refusing those is the caller's job; see `services.alerts`.

    ## No age guard, deliberately

    `close_before` walks backwards with no lower bound and can hand back a bar
    from March, which is why `REFERENCE_MAX_AGE_DAYS` exists. Here the predicate
    is closed on both sides of one day, so a stale reference is unreachable and a
    second guard would only be able to fire spuriously.
    """
    start = utc_day_start(day)
    cur = await conn.execute(
        """
        SELECT bucket, open
        FROM minute_bar
        WHERE instrument_id = %s AND bucket >= %s AND bucket < %s
        ORDER BY bucket ASC
        LIMIT 1
        """,
        (instrument_id, start, start + timedelta(days=1)),
    )
    row = await cur.fetchone()
    return (row["bucket"], row["open"]) if row else None


# -- daily_bar ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DailyBar:
    """One settled daily bar, ready to store.

    An instrument_id rather than a provider symbol: resolving an alias is the
    poller's job, which is what keeps `providers/` free of the database and this
    module free of `providers/`.
    """

    instrument_id: int
    bar_date: date
    adjust_kind: str
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal
    volume: Decimal | None
    src: str
    as_of: datetime


_UPSERT_DAILY = """
INSERT INTO daily_bar
    (instrument_id, bar_date, adjust_kind, open, high, low, close, volume, src, as_of)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (instrument_id, bar_date, adjust_kind) DO UPDATE SET
    open   = EXCLUDED.open,
    high   = EXCLUDED.high,
    low    = EXCLUDED.low,
    close  = EXCLUDED.close,
    volume = EXCLUDED.volume,
    src    = EXCLUDED.src,
    as_of  = EXCLUDED.as_of
"""


async def upsert_daily_bars(conn: AsyncConnection, bars: Sequence[DailyBar]) -> int:
    """Write daily bars, replacing any row already stored for the same key.

    A plain overwrite, where `minute_bar` above merges column by column, and the
    difference is not an inconsistency. A minute bar can arrive in two disjoint
    halves because a streamer restarted inside the minute; a daily bar for a
    settled date arrives whole from one call, so a second write is either the
    same observation again or a correction, and in both cases the newer row wins.

    Two consequences worth knowing about, both intended:

      - migration 016's hand-seeded BTCUSDT reference is replaced the first time
        the poller covers its date, and `src` flips from 'seed' to the provider.
        That row exists to be replaced, but 016's downgrade deletes
        `WHERE src = 'seed'` and stops matching once it has been.
      - re-running a backfill is free.
    """
    if not bars:
        return 0
    await conn.cursor().executemany(
        _UPSERT_DAILY,
        [
            (
                bar.instrument_id,
                bar.bar_date,
                bar.adjust_kind,
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
                bar.src,
                bar.as_of,
            )
            for bar in bars
        ],
    )
    return len(bars)


async def daily_closes(
    conn: AsyncConnection,
    instrument_ids: Sequence[int],
    start: date,
    end: date,
    *,
    adjust_kind: str,
) -> dict[int, list[tuple[date, Decimal]]]:
    """Closes per instrument over [start, end], oldest first.

    One query for the whole portfolio: the value series folds every holding on
    every day, so a per-instrument round trip would be one query per holding per
    read. Instruments with no bars in the range are absent from the result rather
    than present with an empty list -- "we hold this and have no history" is a
    fact the caller has to handle, and an empty list invites a mean over nothing.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT instrument_id, bar_date, close
        FROM daily_bar
        WHERE instrument_id = ANY(%s) AND adjust_kind = %s AND bar_date BETWEEN %s AND %s
        ORDER BY instrument_id, bar_date
        """,
        (list(instrument_ids), adjust_kind, start, end),
    )
    out: dict[int, list[tuple[date, Decimal]]] = {}
    for row in await cur.fetchall():
        out.setdefault(row["instrument_id"], []).append((row["bar_date"], row["close"]))
    return out


async def minute_closes(
    conn: AsyncConnection,
    instrument_ids: Sequence[int],
    start: datetime,
    end: datetime,
) -> dict[int, list[tuple[datetime, Decimal]]]:
    """Minute closes per instrument over `[start, end)`, oldest first.

    `daily_closes`' shape, with two differences that are both properties of the data.

    The interval is **half-open**, because a caller means one UTC day and an inclusive
    `23:59` end is an off-by-one minute nothing would notice -- 1,439 points look exactly
    like 1,440.

    And the result is **sparse in a way the daily one is not**. A missing daily bar means a
    market was shut; a missing minute bar means nothing printed in that minute, which
    happens hundreds of times in a real session (AAPL answers 865 bars across sixteen hours,
    not 960). So a consumer must carry forward *within* the window, and must not read a gap
    as an absent price. An instrument with no rows at all is absent from the result rather
    than present with an empty list, same as `daily_closes` and for the same reason.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT instrument_id, bucket, close
        FROM minute_bar
        WHERE instrument_id = ANY(%s) AND bucket >= %s AND bucket < %s
        ORDER BY instrument_id, bucket
        """,
        (list(instrument_ids), start, end),
    )
    out: dict[int, list[tuple[datetime, Decimal]]] = {}
    for row in await cur.fetchall():
        out.setdefault(row["instrument_id"], []).append((row["bucket"], row["close"]))
    return out


async def minute_bar_days(
    conn: AsyncConnection, instrument_ids: Sequence[int]
) -> dict[date, set[int]]:
    """Which instruments have minute bars on each UTC date.

    The question this answers is "which session can an intraday series be drawn for", and
    it is deliberately **data-driven** rather than calendar-driven: the answer is the newest
    date whose set covers every holding. Deriving it from a trading calendar would need
    `market_clock`, which does not exist, and would still be wrong -- a session the calendar
    says exists but nothing collected is not a session this can draw.

    The UTC date rather than a session date, which is the same named stand-in the rest of
    this codebase uses while `market_clock` is absent. For a portfolio holding both a
    24-hour pair and a US equity there is no single session anyway: the UTC day is the only
    window that contains one of each.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT DISTINCT instrument_id, (bucket AT TIME ZONE 'UTC')::date AS day
        FROM minute_bar
        WHERE instrument_id = ANY(%s)
        """,
        (list(instrument_ids),),
    )
    out: dict[date, set[int]] = {}
    for row in await cur.fetchall():
        out.setdefault(row["day"], set()).add(row["instrument_id"])
    return out


@dataclass(frozen=True, slots=True)
class LatestClose:
    """The newest stored bar for one instrument: which session, and when it closed.

    Three fields rather than a pair because its two callers want different ones.
    The poller resumes from `bar_date + 1 day`; the pricing path builds a
    `PricePoint` from `close` and `as_of`, which is the provider's own close time
    and not our clock.
    """

    bar_date: date
    close: Decimal
    as_of: datetime
    # Who wrote the bar. The pricing path needs it to say whether a settled close came
    # from a market or from a seed, and `latest_daily` is already scoped by `src` for
    # the poller's benefit -- so the value was in the query and simply not returned.
    src: str = ""


async def latest_daily(
    conn: AsyncConnection,
    instrument_ids: Sequence[int],
    *,
    adjust_kind: str,
    src: str | None = None,
) -> dict[int, LatestClose]:
    """The most recent daily close for each instrument.

    The fourth pricing tier, after Redis and `minute_bar`. No age bound here
    either: a bar from March comes back, and `domain/staleness` is what refuses
    it -- a store function withholding a row would make "no bar" and "an old bar"
    arrive identically.

    `src` narrows it to one writer, and the two callers want different things from
    one read -- the shape this codebase has been bitten by repeatedly. A price
    consumer wants the best close there is whoever wrote it; a **poller** wants how
    far its own history reaches, and any other row is not evidence of that. Migration
    016's synthetic row is dated yesterday, so unscoped it read as "yesterday is
    already fetched" and the nightly job fetched nothing at all on a clone's first
    day, leaving a hand-written 61250.10 presented as a settled close.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (instrument_id) instrument_id, bar_date, close, as_of, src
        FROM daily_bar
        WHERE instrument_id = ANY(%s) AND adjust_kind = %s
          AND (%s::text IS NULL OR src = %s)
        ORDER BY instrument_id, bar_date DESC
        """,
        (list(instrument_ids), adjust_kind, src, src),
    )
    return {
        row["instrument_id"]: LatestClose(
            bar_date=row["bar_date"],
            close=row["close"],
            as_of=row["as_of"],
            src=row["src"],
        )
        for row in await cur.fetchall()
    }
