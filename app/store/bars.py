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
"""

from __future__ import annotations

from collections.abc import Sequence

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
