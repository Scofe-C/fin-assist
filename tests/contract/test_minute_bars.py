"""The minute_bar merge rule against a real Postgres.

The case worth testing is a streamer restart mid-minute: two writers each hold
a disjoint half of the same instrument-minute, and both halves are real. Every
column merges differently, and the whole point of the test is that no column
merges by accident.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio

from app.domain.ticks import MinuteBar
from app.store.bars import upsert_minute_bars

pytestmark = pytest.mark.asyncio

BUCKET = datetime(2026, 8, 5, 14, 23, 0, tzinfo=UTC)


@pytest_asyncio.fixture
async def instrument_id(conn) -> int:
    """A throwaway instrument. Rolled back with the rest of the test."""
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('equity', 'XNAS', 'TEST.BARS', 'USD', 'contract test')
        RETURNING id
        """
    )
    row = await cur.fetchone()
    return row["id"]


def bar(instrument_id: int, **overrides) -> MinuteBar:
    base = {
        "instrument_id": instrument_id,
        "bucket": BUCKET,
        "open": Decimal("10"),
        "high": Decimal("12"),
        "low": Decimal("9"),
        "close": Decimal("11"),
        "volume": Decimal("100"),
        "tick_count": 4,
        "src": "test",
    }
    base.update(overrides)
    return MinuteBar(**base)  # type: ignore[arg-type]


async def read(conn, instrument_id: int, bucket: datetime = BUCKET) -> dict:
    cur = await conn.execute(
        "SELECT * FROM minute_bar WHERE instrument_id=%s AND bucket=%s",
        (instrument_id, bucket),
    )
    row = await cur.fetchone()
    assert row is not None
    return row


async def test_a_single_bar_round_trips_as_decimal(conn, instrument_id):
    await upsert_minute_bars(conn, [bar(instrument_id, close=Decimal("11.25"))])
    row = await read(conn, instrument_id)
    assert row["close"] == Decimal("11.25")
    assert isinstance(row["close"], Decimal)


async def test_the_second_half_of_a_minute_merges_rather_than_replacing(conn, instrument_id):
    """A restart at 14:23:30 produces two disjoint halves of one minute."""
    first = bar(
        instrument_id,
        open=Decimal("10"),
        high=Decimal("12"),
        low=Decimal("9"),
        close=Decimal("11"),
        volume=Decimal("100"),
        tick_count=4,
    )
    second = bar(
        instrument_id,
        open=Decimal("11.5"),
        high=Decimal("15"),
        low=Decimal("11"),
        close=Decimal("14"),
        volume=Decimal("50"),
        tick_count=3,
    )
    await upsert_minute_bars(conn, [first])
    await upsert_minute_bars(conn, [second])

    row = await read(conn, instrument_id)
    # open from the earlier writer, close from the later one -- a bar's open
    # is its first trade and its close is its last, and the two writers are
    # ordered in time.
    assert row["open"] == Decimal("10")
    assert row["close"] == Decimal("14")
    assert row["high"] == Decimal("15")
    assert row["low"] == Decimal("9")
    assert row["tick_count"] == 7
    assert row["volume"] == Decimal("150")


async def test_high_and_low_are_order_independent(conn, instrument_id):
    """GREATEST/LEAST, so the two flushes arriving out of order cannot corrupt
    the field the alert sustain check reads."""
    low_half = bar(instrument_id, high=Decimal("12"), low=Decimal("9"))
    high_half = bar(instrument_id, high=Decimal("15"), low=Decimal("11"))
    await upsert_minute_bars(conn, [high_half])
    await upsert_minute_bars(conn, [low_half])
    row = await read(conn, instrument_id)
    assert (row["high"], row["low"]) == (Decimal("15"), Decimal("9"))


async def test_an_unknown_volume_on_either_side_makes_the_total_unknown(conn, instrument_id):
    await upsert_minute_bars(conn, [bar(instrument_id, volume=Decimal("100"))])
    await upsert_minute_bars(conn, [bar(instrument_id, volume=None)])
    assert (await read(conn, instrument_id))["volume"] is None


async def test_an_unknown_volume_stays_null_and_never_becomes_zero(conn, instrument_id):
    await upsert_minute_bars(conn, [bar(instrument_id, volume=None)])
    assert (await read(conn, instrument_id))["volume"] is None


async def test_different_minutes_are_different_rows(conn, instrument_id):
    await upsert_minute_bars(
        conn,
        [
            bar(instrument_id, bucket=BUCKET),
            bar(instrument_id, bucket=BUCKET + timedelta(minutes=1)),
        ],
    )
    cur = await conn.execute(
        "SELECT count(*) AS n FROM minute_bar WHERE instrument_id=%s", (instrument_id,)
    )
    assert (await cur.fetchone())["n"] == 2


async def test_an_empty_batch_is_a_no_op(conn, instrument_id):
    assert await upsert_minute_bars(conn, []) == 0


async def test_an_unknown_instrument_is_rejected_by_the_foreign_key(conn, instrument_id):
    """Why the pipeline filters ids before flushing.

    One unresolvable id fails the whole batch, and the flush retries, so it
    would fail it again -- every legitimate bar in that batch never lands.
    """
    import psycopg

    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        await upsert_minute_bars(conn, [bar(-1)])
    await conn.rollback()


async def test_crypto_quantities_keep_their_precision(conn, instrument_id):
    """qty is numeric(38,18); a bar volume of 0.015 BTC must not round to 0."""
    await upsert_minute_bars(conn, [bar(instrument_id, volume=Decimal("0.000000000000000015"))])
    assert (await read(conn, instrument_id))["volume"] == Decimal("0.000000000000000015")
