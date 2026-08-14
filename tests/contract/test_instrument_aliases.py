"""instrument_alias: the rows migration 014 seeds, and the lookup over them.

Contract rather than unit, because what is being checked is that the seeded
data and the query agree with the schema -- a mapping that resolves in a fake
and not in Postgres has told you nothing.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import psycopg
import pytest

from app.store.instruments import aliases_for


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


def _seed_aliases() -> tuple[tuple[str, str, int], ...]:
    """Migration 014's ALIASES. Loaded by path because the module name starts
    with a digit and cannot be imported normally."""
    path = (
        Path(__file__).resolve().parents[2]
        / "migrations"
        / "versions"
        / "014_seed_instrument_alias.py"
    )
    spec = importlib.util.spec_from_file_location("seed_014", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ALIASES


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
