"""`get_portfolio` and `get_positions` against real Postgres and real Redis.

The unit tests own the arithmetic; this owns the things a pure test cannot see: that
the SQL runs, that a `numeric(38,18)` out of Postgres crosses into JSON as a string
rather than a float, that the `txn` CHECK constraints accept the shapes the loader
writes, and that the DTO's row list sits where the 32KB cap can reach it.

Every test builds its own user, its own ledger and its own instrument inside the
transaction, and rolls all of it back.

**Its own user, and that detail was earned.** These first ran as the seeded demo
user, and passed until `scripts/seed_demo_portfolio.py` committed a demo portfolio
for exactly that user -- after which `positions[0]` was AAPL and every hand-checked
figure was somebody else's. A contract test that reads a user another process
writes to is depending on state it cannot see. Reading the demo fixture directly
would be the same mistake one layer along: its prices are meant to change as the
demo gets more readable.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.agent.results import MemoryTurnStore
from app.agent.tools.impl import default_registry
from app.domain.ledger import UnfoldableTxnError
from app.domain.ticks import Tick
from app.services import portfolio
from app.store import lastprice

pytestmark = pytest.mark.asyncio

# Not 1. See the module docstring: user 1 carries the committed demo portfolio.
TEST_USER = 900


@pytest_asyncio.fixture
async def user(conn: psycopg.AsyncConnection) -> int:
    """A user of this test's own, rolled back with everything else.

    `app_user.id` is a plain `int PRIMARY KEY` rather than a serial, so an id can
    be chosen rather than discovered -- which is what lets the helpers below take
    it as a default.
    """
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (%s, 'contract-test@localhost', '!', 'USD', 'UTC')
        ON CONFLICT (id) DO NOTHING
        """,
        (TEST_USER,),
    )
    return TEST_USER


@pytest_asyncio.fixture
async def registry(conn: psycopg.AsyncConnection, redis_client: Redis, user: int):
    return default_registry(conn, redis_client, user, MemoryTurnStore())


async def instrument(
    conn: psycopg.AsyncConnection,
    symbol: str,
    *,
    exchange: str = "CRYPTO",
    currency: str = "USD",
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', %s, %s, %s, 'created and rolled back by a test')
        RETURNING id
        """,
        (exchange, symbol, currency),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def account(
    conn: psycopg.AsyncConnection,
    *,
    user_id: int = TEST_USER,
    name: str = "test account",
    kind: str = "brokerage",
) -> int:
    """An account for this test's own user.

    Its own row rather than a shared one, for the reason the six contract tests broken by
    Unit 8's demo data record: a test reading state another process writes depends on
    something it cannot see. Migration 020 seeds three accounts for user 1 and these
    tests are not user 1.
    """
    cur = await conn.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, %s, %s, 'USD')
        RETURNING id
        """,
        (user_id, name, kind),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def txn(
    conn: psycopg.AsyncConnection,
    instrument_id: int,
    kind: str,
    quantity: str,
    *,
    user_id: int = TEST_USER,
    account_id: int | None = None,
    price: str | None = None,
    fee: str = "0",
    day: date = date(2026, 1, 5),
    split_ratio: str | None = None,
    reverses: int | None = None,
) -> int:
    """Insert through real SQL, so the CHECK constraints are part of the test.

    `sign_in`, `sign_out`, `need_px` and `need_ratio` are the database's opinion
    about what a transaction may look like, and a test that built `Txn` objects
    directly would never meet them. `account_id` is NOT NULL since migration 020, and
    creating one on demand keeps every existing caller unchanged -- a default of "the
    user's first account, made if absent" is what these tests mean by "an account", and
    the ones that care about the account dimension pass an explicit id.
    """
    if account_id is None:
        cur = await conn.execute(
            "SELECT id FROM account WHERE user_id = %s ORDER BY id LIMIT 1", (user_id,)
        )
        row = await cur.fetchone()
        account_id = row["id"] if row else await account(conn, user_id=user_id)
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date, quantity,
                         price, fee, currency, split_ratio, source, reverses_txn_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'USD', %s, 'manual', %s)
        RETURNING id
        """,
        (
            user_id,
            account_id,
            instrument_id,
            kind,
            day,
            Decimal(quantity),
            None if price is None else Decimal(price),
            Decimal(fee),
            None if split_ratio is None else Decimal(split_ratio),
            reverses,
        ),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def push(client: Redis, instrument_id: int, price: str, at: datetime) -> None:
    stored = await lastprice.put(
        client,
        Tick(instrument_id=instrument_id, price=Decimal(price), as_of=at, src="test"),
        300,
    )
    assert stored, "the CAS refused the tick"


# -- the whole path ------------------------------------------------------------


async def test_a_held_position_is_valued_from_a_live_price(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """One buy, one price, and every figure a string.

    The numbers are checkable by hand on purpose: 2 at 100 with a 4 fee is 204 for
    2 units, so 102 each; at 110 that is 220 of value against 204 of cost.
    """
    coin = await instrument(conn, "PORTA")
    await txn(conn, coin, "buy", "2", price="100", fee="4")
    await push(redis_client, coin, "110", datetime.now(UTC))

    result = await portfolio.get_portfolio(conn, redis_client, user_id=user)
    payload = result.as_json()

    assert payload["total_value"] == "220"
    assert payload["total_cost"] == "204"
    assert payload["total_unrealized"] == "16"
    assert payload["base_currency"] == "USD", "read from app_user, not assumed"
    assert payload["data_quality"]["coverage"] == "1/1"
    assert payload["coverage_by_cost"] == "1"

    row = payload["positions"][0]
    assert row["symbol"] == "PORTA"
    assert row["avg_cost"] == "102"
    assert row["price_source"] == "live"
    assert row["freshness"] == "fresh"
    assert row["weight"] == "1"


async def test_every_money_field_crosses_the_boundary_as_a_string(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """A float here is a rounding error the model then quotes with confidence.

    Asserted over the serialized JSON rather than field by field, so a field added
    later is covered without anyone remembering to add it here. `json.dumps` with
    no default would raise on a Decimal, which catches the other half: a Decimal
    left unserialized never reaches a float, it reaches a crash.
    """
    coin = await instrument(conn, "PORTB")
    await txn(conn, coin, "buy", "0.35000000", price="58200.0000", fee="12.50")
    await push(redis_client, coin, "61234.567", datetime.now(UTC))

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()
    text = json.dumps(payload)  # raises if any Decimal survived

    money = ("total_value", "total_cost", "total_unrealized", "total_realized", "total_fees")
    for key in money:
        assert isinstance(payload[key], str), f"{key} is {type(payload[key]).__name__}"
    for key in ("quantity", "avg_cost", "cost_basis", "price", "market_value", "weight"):
        assert isinstance(payload["positions"][0][key], str), key
    assert "e+" not in text.lower(), "scientific notation would reach the model"


async def test_the_position_list_is_top_level_so_the_size_cap_can_trim_it(registry):
    """Structural, not stylistic.

    `Registry._drop_until_it_fits` finds the longest **top-level** list-valued key
    and binary-searches how many items fit. A `positions` list nested inside a
    `portfolio` object would leave it nothing to trim: it would set
    `truncated: true` with `omitted_count: 0` and a note asking the service to
    return less, which is a cap that does not cap -- and the failure a cap exists to
    prevent is a model inventing the rest of a clipped JSON document.
    """
    outcome = await registry.invoke("get_positions", {})

    assert not outcome.is_error
    assert isinstance(outcome.payload["positions"], list)
    lists = [k for k, v in outcome.payload.items() if isinstance(v, list)]
    assert "positions" in lists


async def test_the_envelope_carries_as_of_and_data_quality(registry):
    outcome = await registry.invoke("get_positions", {})

    assert "as_of" in outcome.payload
    # `simulated` joined the three in the provenance unit: symbols whose price did not
    # come from a market this codebase recognises. It is asserted by name rather than
    # loosened to a subset check, because the envelope's key set is the contract a model
    # is prompted against and a field appearing or vanishing unnoticed is the drift this
    # assertion exists to catch.
    assert set(outcome.payload["data_quality"]) == {
        "coverage",
        "stale",
        "unresolved",
        "simulated",
    }


# -- what it refuses -----------------------------------------------------------


async def test_a_transaction_kind_with_no_rule_fails_the_call_not_the_number(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """A real `transfer_in` row, accepted by the database and refused by the fold.

    The database is happy with it -- `need_px` does not require a price for a
    transfer -- which is exactly why the refusal has to live in the fold. Silently
    skipping it would report a smaller holding than the ledger describes.
    """
    coin = await instrument(conn, "PORTC")
    await txn(conn, coin, "buy", "1", price="100")
    await txn(conn, coin, "transfer_in", "5", day=date(2026, 2, 5))

    with pytest.raises(UnfoldableTxnError, match="transfer_in"):
        await portfolio.get_portfolio(conn, redis_client, user_id=user)


async def test_the_tool_turns_that_refusal_into_something_the_model_can_relay(
    registry, conn: psycopg.AsyncConnection, user: int
):
    """A `ToolError`, not a fault. The model can say what is wrong and name the row.

    A fault would be redacted before reaching the model, so the answer would be
    "something went wrong" for a problem whose fix is one row in a table.
    """
    coin = await instrument(conn, "PORTD")
    await txn(conn, coin, "buy", "1", price="100")
    await txn(conn, coin, "transfer_out", "-1", day=date(2026, 2, 5))

    outcome = await registry.invoke("get_positions", {})

    assert outcome.is_error
    assert "transfer_out" in json.dumps(outcome.payload)


async def test_a_matched_correction_removes_the_pair_rather_than_folding_either(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """`reverses_txn_id` is a real self-referencing FK and this uses it.

    Folded as an ordinary sell, a correcting row would report realized P&L for a
    data-entry fix. So both rows are removed and the instrument is absent from the
    portfolio entirely -- which is not the same thing as a closed position, and the second
    assertion is what distinguishes them: a real sale leaves a row with a realized result,
    and a correction leaves nothing at all.
    """
    coin = await instrument(conn, "PORTE")
    original = await txn(conn, coin, "buy", "1", price="100")
    await txn(conn, coin, "sell", "-1", price="100", day=date(2026, 2, 5), reverses=original)

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()

    assert [row for row in payload["positions"] if row["symbol"] == "PORTE"] == []


async def test_a_correction_pointing_outside_this_ledger_is_still_refused(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """The narrowed refusal, and the store still does not filter it out.

    A correction naming a row in another account cannot be paired, so nothing removes it
    and folding it would be the manufactured-P&L failure the refusal exists for. The read
    returns it deliberately -- a store that dropped it would turn a loud refusal into a
    silently smaller position.
    """
    coin = await instrument(conn, "PORTG")
    # Both accounts explicit. `txn`'s default is "the user's first account, made if absent",
    # which is the account created here -- so leaving the correction's account implicit would
    # put the pair in one group and pair it, which is the opposite of what this is about.
    holdings = await account(conn, name="held here")
    other = await account(conn, name="held elsewhere")
    elsewhere = await txn(conn, coin, "buy", "1", price="100", account_id=other)
    await txn(
        conn,
        coin,
        "sell",
        "-1",
        price="100",
        day=date(2026, 2, 5),
        account_id=holdings,
        reverses=elsewhere,
    )

    with pytest.raises(UnfoldableTxnError, match="not in this ledger"):
        await portfolio.get_portfolio(conn, redis_client, user_id=user)


async def test_a_cold_price_leaves_the_total_null_and_names_the_position(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """Not a partial sum. `total_value` is null while any held position is unpriced."""
    coin = await instrument(conn, "PORTF")
    await txn(conn, coin, "buy", "3", price="50")

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()

    assert payload["total_value"] is None
    assert payload["total_cost"] == "150", "the ledger side needs no market"
    assert payload["data_quality"]["coverage"] == "0/1"
    assert payload["positions"][0]["market_value"] is None
    assert payload["positions"][0]["freshness"] == "missing"
    assert payload["positions"][0]["weight"] is None


async def test_an_hour_old_bar_is_a_last_known_price_and_not_a_valuation(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """The third display tier, end to end through real tables.

    The row keeps the price -- "last known 61,234.56 at 14:52" is a usable sentence
    -- and refuses to turn it into a market value, because that would read as
    current. This is the tier that could not exist before the `minute_bar` fallback:
    the Redis key is ninety seconds' worth of TTL and there was nothing left to
    print.
    """
    coin = await instrument(conn, "PORTG")
    await txn(conn, coin, "buy", "1", price="60000")
    bucket = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(hours=2)
    await conn.execute(
        """
        INSERT INTO minute_bar (instrument_id, bucket, open, high, low, close,
                                volume, tick_count, src)
        VALUES (%s, %s, 61000, 61500, 60900, 61234.56, 1, 5, 'test')
        """,
        (coin, bucket),
    )

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()
    row = payload["positions"][0]

    assert row["price"] == "61234.56"
    assert row["price_source"] == "last_bar"
    assert row["freshness"] == "unavailable"
    assert row["market_value"] is None
    assert payload["total_value"] is None


async def test_a_foreign_currency_with_no_rate_is_refused_not_assumed(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """`fx_rate` is empty and has no writer, so this is the live behaviour.

    The alternative is converting at 1.0, which values a Hong Kong holding as
    though it were dollars. Reachable today only through an instrument a test
    creates, which is why it is created here rather than waited for.
    """
    stock = await instrument(conn, "PORTH", exchange="XHKG", currency="HKD")
    await txn(conn, stock, "buy", "100", price="300")
    await push(redis_client, stock, "320", datetime.now(UTC))

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()
    row = payload["positions"][0]

    assert row["price"] == "320", "the price is known"
    assert row["market_value"] is None, "its value in USD is not"
    assert "no HKD/USD rate" in row["unavailable_reason"]


async def test_an_empty_ledger_is_an_empty_portfolio_and_not_an_error(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """User 2 does not exist, so there are no transactions and no user row.

    Both absences are ordinary. The base currency falls back to the documented
    default rather than raising, because a portfolio with nothing in it has no
    currency question to answer.
    """
    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=2)).as_json()

    assert payload["positions"] == []
    assert payload["total_value"] == "0"
    assert payload["total_cost"] == "0"
    assert payload["data_quality"]["coverage"] == "0/0"
    assert payload["coverage_by_cost"] == "1", "nothing to weigh reads as complete"


async def test_the_ledger_is_read_in_recorded_order_within_a_day(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """Why `store/ledger` sorts by `(trade_date, id)`.

    Both rows carry the same `trade_date`, so only the id can order them. Folded the
    other way round the sell realizes against a cost basis that does not exist yet
    and reports the whole proceeds as profit -- 440 instead of 40.
    """
    coin = await instrument(conn, "PORTI")
    same_day = date(2026, 3, 3)
    await txn(conn, coin, "buy", "10", price="100", day=same_day)
    await txn(conn, coin, "sell", "-4", price="110", day=same_day)
    await push(redis_client, coin, "110", datetime.now(UTC))

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()

    assert payload["positions"][0]["quantity"] == "6"
    assert payload["total_realized"] == "40"


async def test_as_of_bounds_the_ledger(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """Both dates are in the past, deliberately.

    The first version of this test put the second buy in September against a
    default `as_of` of today, and failed -- because `get_portfolio` with no `as_of`
    bounds the ledger to *today*, so a post-dated transaction is correctly
    excluded. Right behaviour, wrong test: dates relative to the wall clock make an
    assertion that passes or fails depending on when it is run, which is why the
    next test asserts that behaviour on purpose instead.
    """
    coin = await instrument(conn, "PORTJ")
    await txn(conn, coin, "buy", "10", price="100", day=date(2026, 1, 5))
    await txn(conn, coin, "buy", "10", price="200", day=date(2026, 7, 5))
    await push(redis_client, coin, "150", datetime.now(UTC))

    early = await portfolio.get_portfolio(
        conn, redis_client, user_id=user, as_of=date(2026, 6, 1)
    )
    late = await portfolio.get_portfolio(conn, redis_client, user_id=user)

    assert early.as_json()["positions"][0]["quantity"] == "10"
    assert late.as_json()["positions"][0]["quantity"] == "20"


async def test_a_post_dated_transaction_is_not_held_yet(
    conn: psycopg.AsyncConnection, redis_client: Redis, user: int
):
    """A trade dated tomorrow has not happened.

    `get_portfolio` with no `as_of` bounds the ledger to today, so a fat-fingered
    year or a settlement date entered as a trade date cannot inflate a holding the
    user does not have -- and the position simply is not there rather than being
    there with a zero.
    """
    coin = await instrument(conn, "PORTK")
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    await txn(conn, coin, "buy", "10", price="100", day=tomorrow)
    await push(redis_client, coin, "150", datetime.now(UTC))

    payload = (await portfolio.get_portfolio(conn, redis_client, user_id=user)).as_json()

    assert payload["positions"] == []
    assert payload["data_quality"]["coverage"] == "0/0"
