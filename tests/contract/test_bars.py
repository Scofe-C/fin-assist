"""`get_bars`: one instrument's daily closes, against a real `daily_bar`.

Three claims, and the first is the only interesting one.

**The series is `raw`.** `domain/types` says valuation marks against `raw` and returns
read `back`, and a price chart is the first thing here that is neither -- it is a picture
of what the instrument traded at. So the test writes *both* series with deliberately
different closes and asserts which one comes back, because a function reading the wrong
`adjust_kind` returns a plausible series either way and nothing downstream could tell.

**An unknown symbol refuses and an unknown range falls back.** The asymmetry
`get_period_pnl` states, restated here because a second endpoint could easily have made
the other choice.

**No history is not an empty list.** A symbol with no bars in the window answers
`no_history` rather than `points: []`, which would read as a market that did not trade.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio

from app.services import portfolio
from app.store.bars import DailyBar, upsert_daily_bars

pytestmark = pytest.mark.asyncio

TEST_USER = 909_100
THROUGH = date(2026, 8, 28)


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Remove every instrument this suite made, and its bars.

    These tests **commit**, because `upsert_daily_bars` writes through partitions that a
    rolled-back transaction would leave uncreated. So the rows outlive the test, and a run
    killed half way leaves the next one inheriting them -- which turns a fixture insert
    into a unique violation with nothing on screen to explain it. Before as well as after,
    for that reason.
    """
    await conn.execute(
        "DELETE FROM daily_bar WHERE instrument_id IN "
        "(SELECT id FROM instrument WHERE exchange = 'ZZTEST')"
    )
    await conn.execute("DELETE FROM instrument WHERE exchange = 'ZZTEST'")
    await conn.commit()


@pytest_asyncio.fixture(autouse=True)
async def clean(conn: psycopg.AsyncConnection):
    await _purge(conn)
    yield
    await _purge(conn)


@pytest_asyncio.fixture
async def user(conn: psycopg.AsyncConnection) -> int:
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'bars-contract-test@localhost', '!', 'USD', 'UTC')
        ON CONFLICT (id) DO NOTHING
        """,
        (TEST_USER,),
    )
    return TEST_USER


async def instrument(conn: psycopg.AsyncConnection, symbol: str, currency: str = "USD") -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (display_symbol, exchange, currency, asset_class, is_active)
        VALUES (%s, 'ZZTEST', %s, 'equity', true)
        RETURNING id
        """,
        (symbol, currency),
    )
    row = await cur.fetchone()
    return int(row["id"])


@pytest_asyncio.fixture
async def priced(conn: psycopg.AsyncConnection, user: int) -> int:
    """One instrument with both series, and they disagree on purpose.

    `raw` runs 100, 101, 102 and `back` runs 10, 11, 12. Nothing real looks like that --
    a back-adjusted series is within a corporate action of its raw one -- and that is why
    it is written this way: a test whose two series were close would pass against either.
    """
    instrument_id = await instrument(conn, "ZZBARS")
    days = [date(2026, 8, 26), date(2026, 8, 27), THROUGH]
    await upsert_daily_bars(
        conn,
        [
            DailyBar(
                instrument_id=instrument_id,
                bar_date=day,
                adjust_kind=kind,
                open=Decimal(base),
                high=Decimal(base),
                low=Decimal(base),
                close=Decimal(base) + index,
                volume=Decimal(1),
                src="alpaca",
                # NOT NULL on the partition. It is the provider's stamp, not ours.
                as_of=datetime(day.year, day.month, day.day, 20, tzinfo=UTC),
            )
            for kind, base in (("raw", 100), ("back", 10))
            for index, day in enumerate(days)
        ],
    )
    await conn.commit()
    return instrument_id


async def test_the_series_is_raw_and_says_so(conn, priced):
    """The one decision this function makes, checked against a series built to expose it."""
    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZBARS", range_name="1M", through=THROUGH
    )

    assert result.available
    assert result.adjust_kind == "raw"
    assert [point["close"] for point in result.points] == ["100", "101", "102"]
    assert result.currency == "USD"
    assert result.through == "2026-08-28"


async def test_points_are_oldest_first_and_dated(conn, priced):
    """`plotSeries` projects the x axis off these stamps, so an order it cannot read is a
    chart with no time axis -- and a *reversed* one is a chart that runs backwards without
    saying so."""
    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZBARS", range_name="1M", through=THROUGH
    )

    days = [point["day"] for point in result.points]
    assert days == sorted(days)
    assert days[0] == "2026-08-26"


async def test_a_symbol_is_matched_case_insensitively(conn, priced):
    """A URL segment gets typed by hand more often than a query parameter does."""
    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="zzbars", range_name="1M", through=THROUGH
    )

    assert result.available
    assert result.symbol == "ZZBARS"


async def test_an_unknown_symbol_refuses_and_an_unknown_range_falls_back(conn, priced):
    """Not the same tolerance, and the asymmetry is deliberate: a range is a view
    preference and a subject is what the answer is about."""
    unknown = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZNOSUCH", range_name="1M", through=THROUGH
    )
    assert not unknown.available
    assert unknown.unavailable_kind == "unknown_symbol"
    assert unknown.unavailable_kind in portfolio.BARS_UNAVAILABLE_KINDS

    fallback = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZBARS", range_name="nonsense", through=THROUGH
    )
    assert fallback.available


async def test_a_range_shorter_than_a_day_falls_back_rather_than_refusing(conn, priced):
    """`1D` and `1H` are in the shared range vocabulary and have no points at this
    resolution. Refusing them would make the segmented control's own members answer
    differently on two charts that share a URL parameter."""
    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZBARS", range_name="1D", through=THROUGH
    )

    assert result.available
    assert result.points


async def test_an_instrument_with_no_bars_says_so_rather_than_answering_nothing(conn, user):
    """`no_history` and not `points: []`. An empty list reads as a market that did not
    trade, which is the missing-is-not-zero rule on a series."""
    await instrument(conn, "ZZEMPTY")
    await conn.commit()

    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZEMPTY", range_name="1M", through=THROUGH
    )

    assert not result.available
    assert result.unavailable_kind == "no_history"
    assert result.points == ()


async def test_the_window_bounds_what_comes_back(conn, priced):
    """A range that ends before the data starts is `no_history` and not the whole series
    -- the bound is a `WHERE`, not a slice applied afterwards."""
    result = await portfolio.get_bars(
        conn, user_id=TEST_USER, symbol="ZZBARS", range_name="1W", through=date(2020, 1, 1)
    )

    assert not result.available
    assert result.unavailable_kind == "no_history"
