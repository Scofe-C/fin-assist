"""The daily_bar and fx_rate writers, and the partition guard, against Postgres.

`daily_bar` had one reader and no writer since migration 003; `fx_rate` had two
readers and no rows. This is the first test either has had with data in it.

Every test creates its own instrument, because Unit 8's lesson was that a
contract test reading rows another process writes depends on state it cannot see.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio

from app.providers.binance_rest import days_back
from app.services.partitions import (
    default_partition_rows,
    ensure_months,
    uncovered_months,
)
from app.store.bars import DailyBar, daily_closes, latest_daily, upsert_daily_bars
from app.store.fx import FxRate, latest, on_date, upsert_rates
from app.store.partitions import month_start, months_between, next_month

pytestmark = pytest.mark.asyncio

DAY = date(2026, 8, 14)


@pytest_asyncio.fixture
async def instrument_id(conn) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', 'TEST.DAILY', 'USD', 'contract test')
        RETURNING id
        """
    )
    row = await cur.fetchone()
    return row["id"]


def bar(instrument_id: int, day: date = DAY, **overrides) -> DailyBar:
    base = {
        "instrument_id": instrument_id,
        "bar_date": day,
        "adjust_kind": "raw",
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("1234.5"),
        "src": "binance_rest",
        "as_of": datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
    }
    return DailyBar(**{**base, **overrides})


async def test_a_bar_round_trips_with_its_decimals_intact(conn, instrument_id):
    assert await upsert_daily_bars(conn, [bar(instrument_id)]) == 1

    stored = await latest_daily(conn, [instrument_id], adjust_kind="raw")
    assert (stored[instrument_id].bar_date, stored[instrument_id].close) == (DAY, Decimal("105"))
    assert stored[instrument_id].as_of.hour == 23

    cur = await conn.execute(
        "SELECT * FROM daily_bar WHERE instrument_id = %s", (instrument_id,)
    )
    row = await cur.fetchone()
    assert (row["open"], row["high"], row["low"]) == (
        Decimal("100"),
        Decimal("110"),
        Decimal("95"),
    )
    assert row["volume"] == Decimal("1234.5")
    assert row["as_of"].hour == 23, "the provider's close time, not our clock"


async def test_re_polling_a_settled_date_overwrites_and_flips_src(conn, instrument_id):
    """Migration 016's seeded reference, and why re-running a backfill is free.

    A daily bar arrives whole from one call, so the newer row wins outright --
    unlike minute_bar, which merges column by column because its two halves are
    both real. The seeded row exists to be replaced; what does not survive the
    replacement is 016's downgrade, which deletes WHERE src = 'seed'.
    """
    await upsert_daily_bars(conn, [bar(instrument_id, close=Decimal("61250.10"), src="seed")])
    await upsert_daily_bars(conn, [bar(instrument_id, close=Decimal("64532.10"))])

    cur = await conn.execute(
        "SELECT close, src, count(*) OVER () AS n FROM daily_bar WHERE instrument_id = %s",
        (instrument_id,),
    )
    rows = await cur.fetchall()
    assert len(rows) == 1, "a second write is the same row, not a second one"
    assert (rows[0]["close"], rows[0]["src"]) == (Decimal("64532.10"), "binance_rest")


async def test_raw_and_back_are_different_rows_and_do_not_leak(conn, instrument_id):
    """adjust_kind is in the primary key precisely so these cannot be confused:
    valuation reads raw, returns and GARCH read back."""
    await upsert_daily_bars(
        conn,
        [
            bar(instrument_id, close=Decimal("105")),
            bar(instrument_id, adjust_kind="back", close=Decimal("26.25")),
        ],
    )

    raw = await latest_daily(conn, [instrument_id], adjust_kind="raw")
    back = await latest_daily(conn, [instrument_id], adjust_kind="back")
    assert raw[instrument_id].close == Decimal("105")
    assert back[instrument_id].close == Decimal("26.25")


async def test_daily_closes_is_one_query_ordered_oldest_first(conn, instrument_id):
    days = [date(2026, 8, d) for d in (10, 11, 12, 13, 14)]
    await upsert_daily_bars(
        conn, [bar(instrument_id, day, close=Decimal(100 + n)) for n, day in enumerate(days)]
    )

    series = await daily_closes(
        conn, [instrument_id], date(2026, 8, 11), date(2026, 8, 13), adjust_kind="raw"
    )
    assert series[instrument_id] == [
        (date(2026, 8, 11), Decimal("101")),
        (date(2026, 8, 12), Decimal("102")),
        (date(2026, 8, 13), Decimal("103")),
    ]


async def test_an_instrument_with_no_history_is_absent_not_empty(conn, instrument_id):
    """"We hold this and have no bars" is a fact the caller must handle. An empty
    list invites a mean over nothing."""
    series = await daily_closes(conn, [instrument_id], DAY, DAY, adjust_kind="raw")
    assert instrument_id not in series
    assert await latest_daily(conn, [instrument_id], adjust_kind="raw") == {}


async def test_no_instruments_makes_no_query(conn):
    assert await daily_closes(conn, [], DAY, DAY, adjust_kind="raw") == {}
    assert await latest_daily(conn, [], adjust_kind="raw") == {}
    assert await upsert_daily_bars(conn, []) == 0


# -- fx_rate --------------------------------------------------------------------


# XTS is ISO 4217's code reserved for testing, so these rows cannot collide with a
# pair the real poller writes. They did: `latest()` is DISTINCT ON (base, quote), and
# once `daily_fx` had run for real the table held a newer EUR/USD row than the one
# these tests insert -- so three of them started asserting against the provider's rate.
# Third time this suite has depended on the absence of rows it did not create.
def rate(day: date, value: str, base: str = "XTS", quote: str = "USD") -> FxRate:
    return FxRate(
        base=base,
        quote=quote,
        rate_date=day,
        rate=Decimal(value),
        src="frankfurter",
        as_of=datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
    )


async def test_rates_round_trip_and_re_polling_is_free(conn):
    assert await upsert_rates(conn, [rate(DAY, "1.1567")]) == 1
    assert await upsert_rates(conn, [rate(DAY, "1.1567")]) == 1

    table = await latest(conn)
    assert table.rate("XTS", "USD").rate == Decimal("1.1567")


async def test_on_date_walks_back_over_the_weekend_the_provider_skipped(conn):
    """Frankfurter publishes business days only, so the gap is the normal case
    rather than an outage -- which is why on_date reads "that date, or the most
    recent one before it"."""
    await upsert_rates(conn, [rate(date(2026, 8, 14), "1.1567")])  # a Friday

    saturday = await on_date(conn, date(2026, 8, 15))
    assert saturday.rate("XTS", "USD").rate == Decimal("1.1567")
    # And the date carried back is **Friday's**, not the Saturday that was asked for.
    # That distinction was invisible until the conversion started carrying its date:
    # a page saying "at 1.1567, 15 Aug" would name a day on which nobody published
    # that rate, which is the same class of claim as an `as_of` in the future.
    assert saturday.rate("XTS", "USD").rate_date == date(2026, 8, 14)

    before_any = await on_date(conn, date(2026, 8, 13))
    assert before_any.rate("XTS", "USD") is None


async def test_the_direction_stored_is_the_one_valuation_asks_for(conn):
    """A reciprocal stored here does not fail -- the lookup simply misses, and a
    miss is refused for "no rate", identical to an empty table. So the pair that
    exists has to be the one asked for."""
    await upsert_rates(conn, [rate(DAY, "1.1567")])
    table = await latest(conn)

    assert table.rate("XTS", "USD").rate == Decimal("1.1567")
    assert table.rate("XTS", "USD").rate_date == DAY
    assert table.rate("USD", "XTS") is None

    # The identity is answered without a row and carries no date, because no
    # conversion happened. `is_identity` rather than `rate == 1`, so a pegged pair
    # that genuinely fixes at 1.0000 is still reported as the rate it is.
    same = table.rate("USD", "USD")
    assert same is not None and same.rate == Decimal(1)
    assert same.is_identity and same.rate_date is None


async def test_no_rates_makes_no_query(conn):
    assert await upsert_rates(conn, []) == 0


# -- partitions -----------------------------------------------------------------


async def test_the_default_partition_exists_and_is_empty(conn):
    """Non-empty is not an ops warning to file: Postgres then refuses to create
    the real partition for that month, because attaching one revalidates
    DEFAULT's implicit constraint."""
    assert await default_partition_rows(conn, "daily_bar") == 0
    assert await default_partition_rows(conn, "minute_bar") == 0


async def test_a_table_with_no_default_partition_reads_none_not_zero(conn):
    assert await default_partition_rows(conn, "instrument") is None


async def test_ensure_months_creates_what_is_missing_and_nothing_else(conn):
    far_past = date(2019, 3, 15)
    assert await uncovered_months(conn, "daily_bar", [far_past]) == [date(2019, 3, 1)]

    created = await ensure_months(conn, "daily_bar", far_past, date(2019, 4, 1))
    assert created == ["daily_bar_2019m03", "daily_bar_2019m04"]
    assert await uncovered_months(conn, "daily_bar", [far_past]) == []

    # Re-running is free and reports nothing new, which is what makes it safe to
    # call before every backfill.
    assert await ensure_months(conn, "daily_bar", far_past, date(2019, 4, 1)) == []


async def test_the_three_year_backfill_window_is_already_covered(conn):
    """`--extend-partitions` is a safety valve, not the normal path.

    Migration 003 pre-created 36 months back from the day it *ran*, so coverage
    starts at a fixed month while the backfill's own start slides forward with
    today. That is why the claim holds and keeps holding -- the window can only
    move further inside the covered range, never out of it. Measured rather than
    asserted from the migration's docstring: the first covered month is the one
    the migration ran in, minus 36.
    """
    through = datetime.now(UTC).date() - timedelta(days=1)
    start = days_back(through, 3)
    span = list(months_between(month_start(start), next_month(month_start(through))))

    assert len(span) >= 37, "three years is 36 boundaries plus the current month"
    assert await uncovered_months(conn, "daily_bar", span) == []


async def test_the_monthly_job_still_runs_after_being_rewired(conn):
    """The handler and /metrics both lost their private copies of these two
    queries to services/partitions, and neither had a test that executed them.
    A refactor with nothing running it is a refactor nobody has checked.
    """
    from app.services.jobs.handlers.ensure_partitions import handle
    from app.services.jobs.registry import EmptyPayload, JobMeta

    traceparent = f"00-{'0' * 32}-{'0' * 16}-01"
    meta = JobMeta(id=0, kind="ensure_partitions", traceparent=traceparent, attempts=1)
    await handle(conn, EmptyPayload(), meta)

    # It pre-creates the current month plus three, for both tables, and having
    # just run it there is nothing left uncovered in that window.
    today = datetime.now(UTC).date()
    ahead = [month_start(today), next_month(month_start(today))]
    assert await uncovered_months(conn, "daily_bar", ahead) == []
    assert await uncovered_months(conn, "minute_bar", ahead) == []
