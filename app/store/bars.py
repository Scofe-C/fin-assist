"""minute_bar writes. Statements only, no aggregation logic.

The aggregation lives in domain.ticks; this file is the merge rule, and the
merge rule is the interesting part.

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
from datetime import date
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
