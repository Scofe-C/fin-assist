"""instrument_alias: the rows the seed writes, and the lookup over them.

Contract rather than unit, because what is being checked is that the seeded
data and the query agree with the schema -- a mapping that resolves in a fake
and not in Postgres has told you nothing.

Since Unit 35 this file also carries the premise the streamer is correct *by*.
There is one streamer process per feed, so "one writer for lp:*" became "one
writer per instrument", and what makes that true is that each stream src claims
a disjoint set of instrument ids. Nothing enforces it: the primary key is
(src, provider_symbol), so two srcs pointing at one instrument is a legal pair
of rows. What it costs is not a crash -- `store.bars`' upsert is a column-wise
merge, so `volume` and `tick_count` from two feeds reporting the same trades are
**added** and `src` names whichever process wrote last. The row then describes
neither feed, and nothing anywhere goes red.

Read from the migrations' own tables rather than from the database, for the
reason the 014 test below already gives: hand-inserting an overlapping row is
the documented way to exercise the Finnhub path outside US market hours, and a
test that goes red during a procedure this codebase recommends gets deleted.
What must not happen is such a row arriving by way of the seed.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import psycopg
import pytest

from app.providers.binance import BinanceQuoteProvider
from app.providers.finnhub import MAX_SYMBOLS, FinnhubQuoteProvider
from app.store.instruments import aliases_for

# The srcs a *streamer* subscribes. Taken off the providers rather than written
# out, because these strings are also instrument_alias.src values and Tick.src
# values -- three uses of one name, and a fourth copy here could drift from all
# of them. `alpaca` and `binance_rest` are deliberately absent: they are bar
# srcs, they write daily_bar and not minute_bar, and an instrument carrying one
# of each is the normal case rather than a collision.
STREAM_SRCS = (BinanceQuoteProvider.name, FinnhubQuoteProvider.name)

# Every migration that writes instrument_alias rows.
SEED_MIGRATIONS = (
    "014_seed_instrument_alias.py",
    "018_bar_provider_alias.py",
    "019_seed_demo_instruments.py",
    "021_seed_alpaca_alias.py",
    "025_seed_storage_instruments.py",
)


@pytest.mark.asyncio
async def test_the_seeded_aliases_resolve(conn: psycopg.AsyncConnection):
    binance = await aliases_for(conn, "binance")
    finnhub = await aliases_for(conn, "finnhub_ws")

    assert binance["BTCUSDT"] == 2
    assert finnhub["AAPL"] == 1


def test_the_shipped_seed_gives_each_instrument_one_feed():
    """Finnhub also serves crypto, under a BINANCE: prefix, and that row is
    deliberately not seeded: Block 01 section 5 keeps the free tier's 50-symbol
    websocket quota for US equities. Seeding it would also give instrument 2 two
    live feeds, and a minute_bar row can then silently combine them.

    Read from the migration's own table rather than from the database, because
    inserting that row by hand is the documented way to exercise the Finnhub
    path outside US market hours. A test that goes red during a procedure the
    codebase recommends gets deleted, and then it guards nothing. What must not
    happen is the row arriving by way of the seed.
    """
    feeds_per_instrument: dict[int, int] = {}
    for _src, _symbol, instrument_id in _seed_aliases():
        feeds_per_instrument[instrument_id] = feeds_per_instrument.get(instrument_id, 0) + 1

    assert feeds_per_instrument == {1: 1, 2: 1}


def _seed_aliases(
    migration: str = "014_seed_instrument_alias.py",
) -> tuple[tuple[str, str, int], ...]:
    """One migration's ALIASES. Loaded by path because the module name starts
    with a digit and cannot be imported normally."""
    path = Path(__file__).resolve().parents[2] / "migrations" / "versions" / migration
    spec = importlib.util.spec_from_file_location(f"seed_{migration[:3]}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ALIASES


def _all_seed_aliases() -> tuple[tuple[str, str, int], ...]:
    rows: list[tuple[str, str, int]] = []
    for migration in SEED_MIGRATIONS:
        rows.extend(_seed_aliases(migration))
    return tuple(rows)


def _stream_ids_by_src() -> dict[str, set[int]]:
    out: dict[str, set[int]] = {src: set() for src in STREAM_SRCS}
    for src, _symbol, instrument_id in _all_seed_aliases():
        if src in out:
            out[src].add(instrument_id)
    return out


@pytest.mark.asyncio
async def test_lookups_do_not_leak_across_providers(conn: psycopg.AsyncConnection):
    """A Binance frame saying BTCUSDT must not be resolved through Finnhub's
    row for the same instrument, or a provider outage would be invisible: the
    wrong feed's symbols would keep resolving."""
    assert "BINANCE:BTCUSDT" not in await aliases_for(conn, "binance")
    assert "BTCUSDT" not in await aliases_for(conn, "finnhub_ws")


@pytest.mark.asyncio
async def test_an_unknown_provider_gets_an_empty_map_not_an_error(
    conn: psycopg.AsyncConnection,
):
    """Empty is what makes the adapter refuse to open a socket. It has to be a
    normal return for that path to exist."""
    assert await aliases_for(conn, "no_such_provider") == {}


@pytest.mark.asyncio
async def test_one_provider_symbol_maps_to_one_instrument(conn: psycopg.AsyncConnection):
    """The primary key is the guarantee that a symbol cannot resolve two ways.
    Without it, two rows would silently give whichever the query returned
    first, and a tick would land against a different instrument run to run.
    """
    with pytest.raises(psycopg.errors.UniqueViolation):
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) "
            "VALUES ('binance', 'BTCUSDT', 1)"
        )


@pytest.mark.asyncio
async def test_deactivating_an_instrument_removes_it_from_the_subscription(
    conn: psycopg.AsyncConnection,
):
    """The alias table is the subscription list, so this is how a symbol stops
    being paid for. Filtering here rather than after the fact means the feed is
    never subscribed to something nothing reads."""
    assert "BTCUSDT" in await aliases_for(conn, "binance")

    await conn.execute("UPDATE instrument SET is_active = false WHERE id = 2")
    assert "BTCUSDT" not in await aliases_for(conn, "binance")
    # conn is rolled back by the fixture; the deactivation does not persist.


@pytest.mark.asyncio
async def test_an_alias_cannot_point_at_a_missing_instrument(conn: psycopg.AsyncConnection):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) "
            "VALUES ('binance', 'NOPEUSDT', 999999)"
        )


# -- the one-writer-per-instrument premise --------------------------------------


def test_no_instrument_is_streamed_by_two_feeds():
    """The premise `services/streamer` names and `store/bars` depends on.

    Two streamer processes over one instrument is not a crash. It is a
    `minute_bar` row whose `volume` and `tick_count` are the sum of two feeds
    reporting the same trades, under whichever `src` wrote last -- a row that
    describes neither, with nothing going red anywhere.
    """
    by_src = _stream_ids_by_src()
    overlap = set.intersection(*by_src.values())

    assert overlap == set(), (
        f"instrument(s) {sorted(overlap)} are streamed by more than one feed "
        f"({', '.join(STREAM_SRCS)}); one minute_bar row would then sum two feeds"
    )


def test_every_streamed_instrument_has_exactly_one_stream_src():
    """The same claim counted the other way, so a failure names the instrument
    rather than reporting an empty-set difference."""
    counts: dict[int, list[str]] = {}
    for src, _symbol, instrument_id in _all_seed_aliases():
        if src in STREAM_SRCS:
            counts.setdefault(instrument_id, []).append(src)

    doubled = {i: srcs for i, srcs in counts.items() if len(srcs) > 1}
    assert doubled == {}, f"instruments with two stream feeds: {doubled}"


def test_a_bar_src_beside_a_stream_src_is_legitimate():
    """Stated as a test so nobody "fixes" it.

    Instrument 1 carries `finnhub_ws` (ticks, minute_bar) and `alpaca` (dailies,
    daily_bar). Different tables, different writers, no interaction -- and the
    disjointness rule above is deliberately scoped to stream srcs for exactly
    this reason. A rule over *all* srcs would forbid the shipped seed.
    """
    srcs_for_1 = {src for src, _symbol, i in _all_seed_aliases() if i == 1}

    assert {"finnhub_ws", "alpaca"} <= srcs_for_1
    assert len(srcs_for_1 & set(STREAM_SRCS)) == 1


def test_the_seeded_subscription_fits_the_free_tier_quota():
    """Exceeding it is not a provider error: `subscribe_frames` raises, because
    the surplus would be dropped silently and a partly-subscribed feed is
    indistinguishable from a quiet market.

    Checked against the seed, so adding equities to a migration fails here
    rather than at the socket.
    """
    finnhub_ids = _stream_ids_by_src()[FinnhubQuoteProvider.name]

    assert len(finnhub_ids) <= MAX_SYMBOLS, (
        f"{len(finnhub_ids)} finnhub symbols seeded against a {MAX_SYMBOLS} cap"
    )


@pytest.mark.asyncio
async def test_the_shipped_database_agrees_with_the_seed(conn: psycopg.AsyncConnection):
    """The seed is what the tests above assert; this is what actually ran.

    Deliberately one-directional -- the database may hold *more* than the seed,
    because inserting an overlapping alias by hand is the documented out-of-hours
    procedure. So this checks that every seeded stream row is present, not that
    nothing else is.
    """
    for src in STREAM_SRCS:
        stored = await aliases_for(conn, src)
        seeded = {symbol: i for s, symbol, i in _all_seed_aliases() if s == src}
        missing = {k: v for k, v in seeded.items() if stored.get(k) != v}
        assert missing == {}, f"{src}: seeded rows absent from the database: {missing}"
