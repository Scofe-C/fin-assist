"""The two daily pollers against a real database, with the network stubbed.

The fetchers are replaced rather than called: CI makes no network access, and the
decoders already have captured fixtures. What is under test here is everything
around them -- alias scoping, resume, partial failure, and the partition refusal.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import pytest_asyncio

from app.providers import frankfurter
from app.providers.base import RAW, ProviderBar
from app.services import ingest_poll

pytestmark = pytest.mark.asyncio

TEST_SRC = "test_rest"
END = date(2026, 8, 17)


@pytest_asyncio.fixture
async def two_aliased(conn) -> dict[str, int]:
    """Two instruments of our own, aliased to a source only this test can fetch."""
    aliases = {}
    for symbol, currency in (("TESTA", "USD"), ("TESTB", "USD")):
        cur = await conn.execute(
            """
            INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
            VALUES ('crypto', 'CRYPTO', %s, %s, 'contract test') RETURNING id
            """,
            (symbol, currency),
        )
        instrument_id = (await cur.fetchone())["id"]
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) VALUES (%s,%s,%s)",
            (TEST_SRC, symbol, instrument_id),
        )
        aliases[symbol] = instrument_id
    return aliases


def bar(symbol: str, day: date, close: str) -> ProviderBar:
    return ProviderBar(
        provider_symbol=symbol,
        bar_date=day,
        open=Decimal("1"),
        high=Decimal("2"),
        low=Decimal("0.5"),
        close=Decimal(close),
        volume=Decimal("10"),
        as_of=datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
        adjust_kind=RAW,
    )


def only_source(monkeypatch, fetch) -> None:
    """Poll our source and nothing else, so the run cannot touch seeded data."""
    monkeypatch.setattr(ingest_poll, "BAR_FETCHERS", {TEST_SRC: fetch})


async def test_bars_land_against_the_aliased_instrument(conn, two_aliased, monkeypatch):
    async def fetch(client, symbol, start, end):
        return [bar(symbol, END, "100")]

    only_source(monkeypatch, fetch)
    result = await ingest_poll.poll_daily_bars(conn, through=END)

    assert result.written == 2
    assert result.ok
    stored = await ingest_poll.latest_daily(conn, sorted(two_aliased.values()), adjust_kind=RAW)
    assert {(b.bar_date, b.close) for b in stored.values()} == {(END, Decimal("100"))}


async def test_a_second_run_writes_nothing(conn, two_aliased, monkeypatch):
    """Idempotence is what makes at-least-once delivery safe. Yesterday is stored,
    so resume lands on today, which is past `through`."""
    calls: list[str] = []

    async def fetch(client, symbol, start, end):
        calls.append(symbol)
        return [bar(symbol, END, "100")]

    only_source(monkeypatch, fetch)
    await ingest_poll.poll_daily_bars(conn, through=END)
    again = await ingest_poll.poll_daily_bars(conn, through=END)

    assert again.written == 0
    assert len(calls) == 2, "the second run does not even call the provider"


async def test_one_symbol_failing_is_a_partial_success(conn, two_aliased, monkeypatch):
    """A named failure, not a discarded batch. Retrying the whole run would
    re-fetch the half that worked."""

    async def fetch(client, symbol, start, end):
        if symbol == "TESTA":
            raise RuntimeError("provider said 500")
        return [bar(symbol, END, "100")]

    only_source(monkeypatch, fetch)
    result = await ingest_poll.poll_daily_bars(conn, through=END)

    assert result.written == 1
    assert not result.ok
    assert result.failures == [f"{TEST_SRC}:TESTA: provider said 500"]
    survived = (await ingest_poll.latest_daily(conn, [two_aliased["TESTB"]], adjust_kind=RAW))[
        two_aliased["TESTB"]
    ]
    assert (survived.bar_date, survived.close) == (END, Decimal("100"))


async def test_a_row_from_another_writer_is_not_this_provider_s_watermark(
    conn, two_aliased, monkeypatch
):
    """Migration 016's synthetic row is dated yesterday, which is exactly `through`.

    Read unscoped, that said "yesterday is already stored" and the resume date landed
    past the end, so a fresh clone's first nightly run fetched **nothing** for
    BTCUSDT -- and `price_points`' fourth tier then marked the demo position at a
    hand-written 61250.10 labelled as a settled close. The watermark is per source,
    so the seeded row is overwritten by the first real fetch instead of blocking it.
    """
    seeded = two_aliased["TESTA"]
    await conn.execute(
        """
        INSERT INTO daily_bar (instrument_id, bar_date, adjust_kind, open, high, low,
                               close, volume, src, as_of)
        VALUES (%s, %s, 'raw', 1, 1, 1, 61250.10, 0, 'seed', %s)
        """,
        (seeded, END, datetime(2026, 8, 17, 23, 59, 59, tzinfo=UTC)),
    )

    async def fetch(client, symbol, start, end):
        return [bar(symbol, END, "100")]

    only_source(monkeypatch, fetch)
    result = await ingest_poll.poll_daily_bars(conn, through=END)

    assert result.written == 2, "the seeded row did not stop the fetch"
    stored = await ingest_poll.latest_daily(conn, [seeded], adjust_kind=RAW)
    assert stored[seeded].close == Decimal("100"), "and the real bar replaced it"


async def test_an_alias_with_no_fetcher_is_reported_rather_than_ignored(
    conn, two_aliased, monkeypatch
):
    """Capability before data, the ordering services/alerts already uses: a
    source this build cannot fetch is named in `skipped`, so nobody goes looking
    for a dead feed. `binance_rest` is real and seeded, and is the one that shows
    up here once the test replaces the fetcher table."""

    async def fetch(client, symbol, start, end):
        return []

    only_source(monkeypatch, fetch)
    result = await ingest_poll.poll_daily_bars(conn, through=END)

    assert "binance_rest: no fetcher in this build" in result.skipped


async def test_a_bar_whose_month_has_no_partition_is_refused(conn, two_aliased, monkeypatch):
    """Not written into DEFAULT. Stranded rows make that month's real partition
    uncreatable afterwards, so the cheap moment to fail is now."""
    ancient = date(2019, 5, 2)

    async def fetch(client, symbol, start, end):
        return [bar(symbol, ancient, "100")]

    only_source(monkeypatch, fetch)
    with pytest.raises(ingest_poll.PartitionGapError, match="2019-05-01"):
        await ingest_poll.poll_daily_bars(conn, through=ancient, catchup_days=1)

    assert await ingest_poll.latest_daily(conn, sorted(two_aliased.values()), adjust_kind=RAW) == {}


# -- fx -------------------------------------------------------------------------


async def test_fx_asks_for_the_foreign_currency_as_base(conn, monkeypatch):
    """The direction, which is the one thing about this provider that fails
    silently: store/fx keys (base, quote) and valuation asks
    (instrument currency, portfolio currency)."""
    await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', 'TEST.EUR', 'EUR', 'contract test')
        """
    )
    asked: list[tuple[str, list[str]]] = []

    async def fetch_rates(client, base, quotes, start, end):
        asked.append((base, list(quotes)))
        return [
            frankfurter.ProviderRate(
                base=base, quote=quotes[0], rate_date=END, rate=Decimal("1.1567")
            )
        ]

    monkeypatch.setattr(frankfurter, "fetch_rates", fetch_rates)
    result = await ingest_poll.poll_daily_fx(conn, through=END)

    assert asked == [("EUR", ["USD"])]
    assert result.written == 1

    # `on_date(END)`, not `latest()`. This read `latest()` and started failing the
    # moment the FX window moved to today: the real `daily_fx` job writes a genuinely
    # newer row into this same development database, so the test was asserting against
    # a figure another process owns. Fourth instance of the shape Unit 8 recorded --
    # a contract test depending on state it cannot see -- and here it was a *newer*
    # row rather than a missing one, which is the direction that is easy to miss.
    from app.store.fx import on_date

    table = await on_date(conn, END)
    conversion = table.rate("EUR", "USD")
    assert conversion is not None
    assert conversion.rate == Decimal("1.1567")
    assert conversion.rate_date == END, "the date stored is the date the provider gave"
    assert table.rate("USD", "EUR") is None


async def test_fx_skips_when_every_instrument_is_already_in_the_base_currency(conn, monkeypatch):
    """Saying so beats a silent zero-row success that reads like a provider outage.

    It has to make that state rather than assume it. Migration 019 seeds BTCEUR, so
    this was passing on the shipped instrument set being all-USD -- the same thing
    six contract tests were doing in Unit 8, and the same fix: create the state you
    are testing. Deactivating is what `active_currencies` reads, and the connection
    rolls back.
    """
    await conn.execute("UPDATE instrument SET is_active = false WHERE currency <> 'USD'")

    async def refuse(*_args, **_kwargs):
        raise AssertionError("asked for rates with nothing to convert")

    monkeypatch.setattr(frankfurter, "fetch_rates", refuse)
    result = await ingest_poll.poll_daily_fx(conn, through=END)

    assert result.written == 0
    assert result.skipped == ["no foreign currency to convert"]


async def test_the_fetch_window_ends_on_each_instruments_own_last_session(conn, monkeypatch):
    """The wiring, which the unit tests of `_fetch_bound` cannot see.

    Every other test here passes `through=`, so none of them reaches the calendar
    at all -- and the piece most likely to be wrong is not the rule but the read
    that gets an exchange to it. Two instruments on one source and two venues:
    if `by_ids` were dropped, or the lookup missed, both would land on the same
    bound and this is the only place that would notice.

    Monday 00:00 UTC. Binance closed Sunday like every other day; the US tape's
    last close was Friday's. One source, one run, two windows.
    """
    venues = {}
    for symbol, exchange, asset_class in (
        ("TESTC", "CRYPTO", "crypto"),
        ("TESTD", "XNAS", "equity"),
    ):
        cur = await conn.execute(
            """
            INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
            VALUES (%s, %s, %s, 'USD', 'contract test') RETURNING id
            """,
            (asset_class, exchange, symbol),
        )
        instrument_id = (await cur.fetchone())["id"]
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) VALUES (%s,%s,%s)",
            (TEST_SRC, symbol, instrument_id),
        )
        venues[symbol] = instrument_id

    asked: dict[str, tuple[date, date]] = {}

    async def fetch(client, symbol, start, end):
        asked[symbol] = (start, end)
        return []

    only_source(monkeypatch, fetch)
    monday_midnight = datetime(2026, 8, 17, 0, 0, tzinfo=UTC)
    result = await ingest_poll.poll_daily_bars(conn, now=monday_midnight)

    assert result.ok
    assert asked["TESTC"][1] == date(2026, 8, 16), "the continuous venue settled Sunday"
    assert asked["TESTD"][1] == date(2026, 8, 14), "the US tape last closed on Friday"
