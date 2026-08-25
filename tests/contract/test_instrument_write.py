"""Creating an instrument, against the three doors it has to be stopped at.

Contract rather than unit, and each of the three gates says why. The venue gate is pure
and is tested in `tests/unit/test_venues.py`; what is here is everything that needs the
database to be true: whether the seeded currencies match the venue table, whether the
feed quota is counted the way the streamer counts it, whether an alias collision rolls
the instrument row back with it, and whether the backfill lands in the create's own
transaction.

Every test rolls back -- the `conn` fixture does it -- which matters more here than
usual. `instrument` has no soft delete on this path and `daily_bar` carries a foreign key
to it, so a stray row from a test run is a row a later downgrade would fail on.
"""

from __future__ import annotations

import psycopg
import pytest

from app.domain.venues import STREAM_SRCS, VENUES
from app.services.instruments import (
    CREATE_OUTCOMES,
    FEED_CAPS,
    AliasConflict,
    create_instrument,
)
from app.services.jobs.handlers.backfill_instrument import KIND as BACKFILL_KIND

DEMO_USER = 1

# The symbols these tests create, and they are deliberately not real listings.
#
# Every test here rolls back, so a real ticker looks safe -- and it stopped being safe the
# moment this unit shipped. `TSLA` and `IVV` were the obvious choices for "an instrument
# the seed does not have", and both were added to the development database within minutes
# of the endpoint working, by the verification for this very unit. The suite went red on a
# feature behaving correctly.
#
# So the assumption "this symbol is absent" is no longer one a test may make about anything
# a person might plausibly add. `ZZ`-prefixed symbols are the same convention
# `test_instruments_api.py` uses for its committing probes, and for the same reason.
NEW_EQUITY = "ZZWEQ"
NEW_ETF = "ZZWET"
NEW_CRYPTO = "ZZWCUSDT"


async def _stream_alias_count(conn: psycopg.AsyncConnection, src: str) -> int:
    cur = await conn.execute(
        "SELECT count(*) AS n FROM instrument_alias a JOIN instrument i ON i.id = "
        "a.instrument_id WHERE a.src = %s AND i.is_active",
        (src,),
    )
    row = await cur.fetchone()
    return 0 if row is None else row["n"]


# -- the venue table against the data it claims to describe ----------------------


@pytest.mark.asyncio
async def test_every_seeded_instrument_would_be_admitted_by_its_own_venue(
    conn: psycopg.AsyncConnection,
):
    """The venue table follows the data rather than the data being trimmed to fit it.

    This is the assertion that makes `Venue.currencies` a measurement instead of a
    guess. `CRYPTO` carries USD and EUR because `BTCUSDT` and `BTCEUR` are both seeded on
    it -- read off the table here, so a currency dropped from the map goes red against a
    row that really exists.

    Scoped to venues the table admits: `XSHG` and `XSHE` are excluded on purpose and
    nothing is seeded on them, but this test must not become the reason somebody adds
    them back to make it pass.
    """
    cur = await conn.execute(
        "SELECT exchange, asset_class, currency, display_symbol FROM instrument "
        "ORDER BY display_symbol"
    )
    rows = await cur.fetchall()
    assert rows, "migrations 013, 019 and 025 seed instruments"

    for row in rows:
        venue = VENUES.get(row["exchange"])
        assert venue is not None, f"{row['display_symbol']} is on unadmitted {row['exchange']}"
        assert row["asset_class"] in venue.asset_classes, row["display_symbol"]
        assert row["currency"].strip() in venue.currencies, row["display_symbol"]


@pytest.mark.asyncio
async def test_every_seeded_alias_uses_its_venues_own_sources(conn: psycopg.AsyncConnection):
    """The other half: the source names in the table are the ones the venue map hands
    out, so a create produces aliases indistinguishable from a seeded one."""
    cur = await conn.execute(
        "SELECT a.src, i.exchange, i.display_symbol FROM instrument_alias a "
        "JOIN instrument i ON i.id = a.instrument_id"
    )
    for row in await cur.fetchall():
        venue = VENUES[row["exchange"]]
        assert row["src"] in (venue.stream_src, venue.bar_src), (
            f"{row['display_symbol']} is aliased to {row['src']}, which is neither of "
            f"{row['exchange']}'s sources"
        )


# -- a create that works ---------------------------------------------------------


@pytest.mark.asyncio
async def test_a_created_instrument_gets_both_aliases_and_a_backfill(
    conn: psycopg.AsyncConnection,
):
    result = await create_instrument(
        conn,
        exchange="XNAS",
        display_symbol=NEW_EQUITY,
        asset_class="equity",
        currency="USD",
        name="Tesla, Inc.",
    )
    assert result["outcome"] == "created"
    assert result["instrument_id"] is not None
    assert result["backfill_enqueued"] is True
    assert result["streamed"] is True
    # Not "it is live". The streamer reads its subscription list when it connects, so a
    # granted alias does nothing until that process reconnects -- a state, and a state
    # gets a sentence rather than silence.
    assert result["live_after_restart"] is True

    cur = await conn.execute(
        "SELECT src, provider_symbol FROM instrument_alias WHERE instrument_id = %s ORDER BY src",
        (result["instrument_id"],),
    )
    assert [(r["src"], r["provider_symbol"]) for r in await cur.fetchall()] == [
        ("alpaca", NEW_EQUITY),
        ("finnhub_ws", NEW_EQUITY),
    ]


@pytest.mark.asyncio
async def test_the_backfill_is_enqueued_in_the_creates_own_transaction(
    conn: psycopg.AsyncConnection,
):
    """The property that matters, and it is the reason the enqueue is not in the route.

    An instrument that exists and a backfill that will run commit together or not at all
    -- the same arrangement the alert write and its outbox row have. So the job row is
    visible on **this** connection, before any commit, and there is no path that creates
    the row and forgets to schedule its history.

    `trading_day` stays NULL, which `store/jobs.is_kind_done` filters on: this kind can
    never be another kind's prerequisite, and that is correct, because whether an
    instrument has a history is not a question about a market being open.
    """
    result = await create_instrument(
        conn,
        exchange="CRYPTO",
        display_symbol=NEW_CRYPTO,
        asset_class="crypto",
        currency="USD",
    )
    cur = await conn.execute(
        "SELECT kind, payload, idempotency_key, trading_day FROM job WHERE idempotency_key = %s",
        (f"backfill:{result['instrument_id']}",),
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["kind"] == BACKFILL_KIND
    assert row["payload"]["instrument_id"] == result["instrument_id"]
    assert row["trading_day"] is None


@pytest.mark.asyncio
async def test_creating_an_instrument_writes_no_watchlist_row(
    conn: psycopg.AsyncConnection,
):
    """The one thing this write must not do.

    `alert_rule` has no `instrument_id`; a rule fans out over every T1 instrument the
    user has. Migration 025 records that 019 did exactly this once, put the seeded
    drawdown rule onto an instrument with no reference price, and turned five alert
    contract tests red. Block 02 also separates subscription intent from the fact of
    holding, and adding an instrument is neither.
    """
    before = await conn.execute("SELECT count(*) AS n FROM watchlist")
    start = (await before.fetchone())["n"]

    result = await create_instrument(
        conn,
        exchange="XNYS",
        display_symbol=NEW_EQUITY,
        asset_class="equity",
        currency="USD",
    )
    assert result["outcome"] == "created"

    after = await conn.execute("SELECT count(*) AS n FROM watchlist")
    assert (await after.fetchone())["n"] == start


@pytest.mark.asyncio
async def test_an_unstreamed_instrument_gets_bars_only(conn: psycopg.AsyncConnection):
    """Migration 025's `SPY` decision as a parameter rather than a migration comment."""
    result = await create_instrument(
        conn,
        exchange="ARCX",
        display_symbol=NEW_ETF,
        asset_class="etf",
        currency="USD",
        streamed=False,
    )
    assert result["outcome"] == "created"
    assert result["streamed"] is False
    assert result["live_after_restart"] is False

    cur = await conn.execute(
        "SELECT src FROM instrument_alias WHERE instrument_id = %s",
        (result["instrument_id"],),
    )
    srcs = {r["src"] for r in await cur.fetchall()}
    assert srcs == {"alpaca"}
    assert not srcs & STREAM_SRCS


# -- the three gates -------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_venue_with_no_provider_is_refused_and_writes_nothing(
    conn: psycopg.AsyncConnection,
):
    before = await conn.execute("SELECT count(*) AS n FROM instrument")
    start = (await before.fetchone())["n"]

    result = await create_instrument(
        conn,
        exchange="XSHG",
        display_symbol="600519",
        asset_class="equity",
        currency="CNY",
    )
    assert result["outcome"] == "unknown_venue"
    assert result["instrument_id"] is None

    after = await conn.execute("SELECT count(*) AS n FROM instrument")
    assert (await after.fetchone())["n"] == start


@pytest.mark.asyncio
async def test_the_feed_quota_is_refused_before_the_row_exists(
    conn: psycopg.AsyncConnection,
):
    """The gate whose whole value is *when* it fires.

    `providers/finnhub`'s own check runs at **subscribe** time -- the next reconnect --
    where exceeding the cap does not refuse the fifty-first symbol, it fails the
    connection and takes the other fifty down with it. A row already in the table by then
    is a row somebody has to find and delete under pressure.

    Seeded up to the boundary by aliasing the quota's worth of throwaway symbols to an
    instrument that already exists, so the count is real rather than mocked. Rolled back
    with everything else.
    """
    src = "finnhub_ws"
    cap = FEED_CAPS[src]
    current = await _stream_alias_count(conn, src)
    assert current < cap, "the seed is well under the cap; this test fills the gap"

    for n in range(cap - current):
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) VALUES (%s, %s, 1)",
            (src, f"FILL{n}"),
        )
    assert await _stream_alias_count(conn, src) == cap

    before = await conn.execute("SELECT count(*) AS n FROM instrument")
    start = (await before.fetchone())["n"]

    result = await create_instrument(
        conn,
        exchange="XNAS",
        display_symbol=NEW_EQUITY,
        asset_class="equity",
        currency="USD",
    )
    assert result["outcome"] == "feed_quota_exhausted"
    assert result["instrument_id"] is None

    after = await conn.execute("SELECT count(*) AS n FROM instrument")
    assert (await after.fetchone())["n"] == start


@pytest.mark.asyncio
async def test_a_full_quota_still_admits_a_bars_only_instrument(
    conn: psycopg.AsyncConnection,
):
    """`streamed=False` is an escape and not a downgrade: the quota is a property of one
    feed, and an instrument that never wanted a tick is not blocked by it."""
    src = "finnhub_ws"
    cap = FEED_CAPS[src]
    for n in range(cap - await _stream_alias_count(conn, src)):
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) VALUES (%s, %s, 1)",
            (src, f"FILL{n}"),
        )

    result = await create_instrument(
        conn,
        exchange="XNAS",
        display_symbol=NEW_EQUITY,
        asset_class="equity",
        currency="USD",
        streamed=False,
    )
    assert result["outcome"] == "created"


@pytest.mark.asyncio
async def test_a_quota_that_is_full_of_inactive_instruments_is_not_full(
    conn: psycopg.AsyncConnection,
):
    """The count has to match `aliases_for`, which is what the streamer subscribes from.

    That read filters `is_active`, so counting every row would refuse a create because of
    symbols the feed is not paying for -- two readings of "how many symbols am I
    subscribed to", inside the guard that exists to stop exactly that.
    """
    src = "finnhub_ws"
    cap = FEED_CAPS[src]
    # An inactive instrument with the rest of the quota aliased to it.
    cur = await conn.execute(
        "INSERT INTO instrument (asset_class, exchange, display_symbol, currency, "
        "is_active) VALUES ('equity', 'XNAS', 'ZZTEST', 'USD', false) RETURNING id"
    )
    dormant = (await cur.fetchone())["id"]
    for n in range(cap):
        await conn.execute(
            "INSERT INTO instrument_alias (src, provider_symbol, instrument_id) "
            "VALUES (%s, %s, %s)",
            (src, f"DEAD{n}", dormant),
        )

    result = await create_instrument(
        conn,
        exchange="XNAS",
        display_symbol=NEW_EQUITY,
        asset_class="equity",
        currency="USD",
    )
    assert result["outcome"] == "created"


@pytest.mark.asyncio
async def test_a_symbol_another_instrument_already_owns_on_that_feed_rolls_back(
    conn: psycopg.AsyncConnection,
):
    """The primary key is `(src, provider_symbol)`, so this is reachable.

    It raises rather than returning, and the difference is the transaction: the
    instrument row is already written by the time an alias can collide, so a returned
    refusal would commit an instrument with a missing source -- priced by nothing, by a
    call that said it had refused.

    Driven through a venue whose bar source already has the symbol: `AAPL` is aliased to
    `alpaca` for instrument 1, so a *new* XNYS instrument called `AAPL` passes the
    `(exchange, display_symbol)` unique constraint and then collides on the alias.
    """
    with pytest.raises(AliasConflict) as raised:
        await create_instrument(
            conn,
            exchange="XNYS",
            display_symbol="AAPL",
            asset_class="equity",
            currency="USD",
        )
    assert raised.value.outcome == "symbol_taken_on_feed"

    # **The instrument row is still here**, and this is the assertion that makes the
    # exception necessary rather than stylistic. A Python exception does not abort a
    # Postgres transaction -- `insert_alias` is `ON CONFLICT DO NOTHING`, so nothing
    # errored at the database at all. The row exists and is uncommitted, and what undoes
    # it is the caller's transaction ending badly.
    #
    # Which is precisely why the service must not *return* this refusal: a return is a
    # clean exit, the route's `async with pool.connection()` would commit, and the table
    # would hold an instrument with no source on one side -- created by a call that said
    # it had refused. `test_the_route_commits_nothing_when_an_alias_collides` pins the
    # other half over HTTP.
    cur = await conn.execute(
        "SELECT count(*) AS n FROM instrument WHERE exchange = 'XNYS' AND display_symbol = 'AAPL'"
    )
    assert (await cur.fetchone())["n"] == 1


# -- idempotency -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_creating_an_instrument_that_exists_names_what_it_collided_with(
    conn: psycopg.AsyncConnection,
):
    """`already_exists` carries the **existing** id and enqueues nothing.

    Two separate claims, and the response keeps them apart: `instrument_id` is the
    identity of the thing asked about, so a caller that collided still knows what with,
    while `backfill_enqueued` is about what this call did. Re-fetching three years
    because somebody submitted a form twice is a cost nobody asked for, and an instrument
    that was already there has a nightly poll of its own.
    """
    result = await create_instrument(
        conn,
        exchange="XNAS",
        display_symbol="AAPL",
        asset_class="equity",
        currency="USD",
    )
    assert result["outcome"] == "already_exists"
    assert result["instrument_id"] == 1
    assert result["backfill_enqueued"] is False

    cur = await conn.execute("SELECT count(*) AS n FROM job WHERE idempotency_key = 'backfill:1'")
    assert (await cur.fetchone())["n"] == 0


@pytest.mark.asyncio
async def test_a_repeated_create_of_a_new_instrument_writes_one_row(
    conn: psycopg.AsyncConnection,
):
    """The form's own second press, and the reason it is safe without an idempotency key
    of its own: `(exchange, display_symbol)` is the identity, so the table is the
    deduplication."""
    kwargs = {
        "exchange": "XNAS",
        "display_symbol": NEW_EQUITY,
        "asset_class": "equity",
        "currency": "USD",
    }
    first = await create_instrument(conn, **kwargs)
    second = await create_instrument(conn, **kwargs)

    assert first["outcome"] == "created"
    assert second["outcome"] == "already_exists"
    assert second["instrument_id"] == first["instrument_id"]

    cur = await conn.execute(
        "SELECT count(*) AS n FROM instrument WHERE exchange = 'XNAS' AND display_symbol = %s",
        (NEW_EQUITY,),
    )
    assert (await cur.fetchone())["n"] == 1


@pytest.mark.asyncio
async def test_every_outcome_this_path_can_produce_is_in_the_closed_set(
    conn: psycopg.AsyncConnection,
):
    """The set is mirrored in the frontend and pinned against both catalogues, so an
    outcome invented at a call site reaches a reader as a sentence nobody wrote."""
    cases = [
        ("XNAS", NEW_EQUITY, "equity", "USD"),
        ("XNAS", "AAPL", "equity", "USD"),
        ("XSHG", "600519", "equity", "CNY"),
        ("XNAS", NEW_EQUITY, "crypto", "USD"),
        ("XNAS", NEW_EQUITY, "equity", "EUR"),
    ]
    for exchange, symbol, asset_class, currency in cases:
        result = await create_instrument(
            conn,
            exchange=exchange,
            display_symbol=symbol,
            asset_class=asset_class,
            currency=currency,
        )
        assert result["outcome"] in CREATE_OUTCOMES
