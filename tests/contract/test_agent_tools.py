"""The two tools against real Postgres and real Redis.

Unit tests cover the loop with a fake toolset; this covers the part a fake cannot:
that the SQL runs, that a Decimal from Redis crosses into JSON as a string, and
that the `as_of` and `data_quality` envelope says something true about data that
actually came from somewhere.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.agent.results import MemoryTurnStore
from app.agent.tools.impl import default_registry
from app.domain.ticks import Tick
from app.services import market
from app.store import lastprice

pytestmark = pytest.mark.asyncio

# Migration 016 seeds these: instrument 2 is BTCUSDT on CRYPTO, instrument 1 is
# AAPL on XNAS, and user 1 holds a T1 position in instrument 2.
BTC = 2
USER = 1
PRICE = Decimal("61250.10")


@pytest_asyncio.fixture
async def registry(conn: psycopg.AsyncConnection, redis_client: Redis):
    # The source is the seam `context_retrieve` reads through. An in-memory one
    # here because these tests are about the two tools that touch Postgres and
    # Redis; the Postgres source has its own contract test beside the store.
    return default_registry(conn, redis_client, USER, MemoryTurnStore())


async def push(client: Redis, instrument_id: int, price: Decimal, at: datetime) -> None:
    stored = await lastprice.put(
        client, Tick(instrument_id=instrument_id, price=price, as_of=at, src="test"), 300
    )
    assert stored, "the CAS refused the tick; the test's timestamps are not increasing"


# -- get_quote --------------------------------------------------------------


async def test_a_quote_carries_the_price_as_a_string(registry, redis_client: Redis):
    """Money crosses every JSON boundary as a string, through one entry point. A
    float here would be a rounding error the model then reports with confidence."""
    now = datetime.now(UTC)
    await push(redis_client, BTC, PRICE, now)

    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT"]})

    quote = outcome.payload["quotes"][0]
    assert quote["price"] == "61250.1", "normalize() strips the trailing zero"
    assert isinstance(quote["price"], str)
    # And it round-trips: the string the model reads parses back to the Decimal
    # that was stored.
    assert Decimal(quote["price"]) == PRICE


async def test_the_result_is_json_serializable_as_it_stands(registry, redis_client: Redis):
    """The registry serializes with json.dumps and no custom encoder. A datetime or
    a Decimal left in the payload would raise there rather than here, inside the
    loop, where it would surface as a tool error the model cannot act on."""
    await push(redis_client, BTC, PRICE, datetime.now(UTC))
    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT"]})
    json.dumps(outcome.payload)


async def test_symbols_are_matched_case_insensitively(registry, redis_client: Redis):
    await push(redis_client, BTC, PRICE, datetime.now(UTC))
    outcome = await registry.invoke("get_quote", {"symbols": ["btcusdt"]})
    assert outcome.payload["quotes"][0]["symbol"] == "BTCUSDT"


async def test_the_requested_spelling_is_what_comes_back_as_unresolved(registry):
    """Reported using what the user typed, not our casing -- otherwise telling them
    which symbol failed means matching their input against the table all over
    again."""
    outcome = await registry.invoke("get_quote", {"symbols": ["nosuchticker"]})
    assert outcome.payload["data_quality"]["unresolved"] == ["nosuchticker"]


async def test_one_bad_symbol_still_answers_about_the_others(registry, redis_client: Redis):
    await push(redis_client, BTC, PRICE, datetime.now(UTC))

    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT", "NOPE"]})

    assert outcome.payload["data_quality"]["coverage"] == "1/2"
    assert outcome.payload["data_quality"]["unresolved"] == ["NOPE"]
    assert len(outcome.payload["quotes"]) == 1


async def test_a_missing_price_is_null_and_never_zero(registry):
    """Redis is flushed, so there is no price at all. Zero would be a claim about
    the market; null is a claim about our knowledge, and only one of them is
    true."""
    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT"]})

    quote = outcome.payload["quotes"][0]
    assert quote["price"] is None
    assert "no last price" in quote["unavailable_reason"]
    assert outcome.payload["data_quality"]["coverage"] == "0/1"


async def test_a_stale_price_is_labelled_and_still_returned(registry, redis_client: Redis):
    """`stale` is a display concept -- grey it out, still show it. This layer marks
    and reports; it never withholds. Withholding is what INSUFFICIENT_DATA does on
    the alerting side, and the two must not share a threshold table."""
    now = datetime.now(UTC)
    await push(redis_client, BTC, PRICE, now - timedelta(seconds=120))

    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT"]})

    quote = outcome.payload["quotes"][0]
    assert quote["stale"] is True
    assert quote["price"] == "61250.1", "labelled, not withheld"
    assert "120s old" in quote["unavailable_reason"]
    assert outcome.payload["data_quality"]["stale"] == ["BTCUSDT"]


async def test_the_top_level_as_of_is_the_oldest_contributing_timestamp(
    conn: psycopg.AsyncConnection, redis_client: Redis
):
    """An answer is only as current as its weakest part. Taking the newest would
    let one fresh quote vouch for a stale one."""
    now = datetime.now(UTC)
    await push(redis_client, BTC, PRICE, now - timedelta(seconds=300))
    await push(redis_client, 1, Decimal("225.50"), now)

    result = await market.get_quotes(conn, redis_client, ["BTCUSDT", "AAPL"], now=now)

    assert result.as_of is not None
    assert (now - result.as_of).total_seconds() >= 300


# -- argument handling ------------------------------------------------------


async def test_a_bare_string_where_a_list_belongs_is_accepted(registry, redis_client: Redis):
    """The most common shape error a model makes here. The intent is unambiguous,
    and rejecting it burns a tool call and a turn to teach nothing."""
    await push(redis_client, BTC, PRICE, datetime.now(UTC))
    outcome = await registry.invoke("get_quote", {"symbols": "BTCUSDT"})
    assert not outcome.is_error
    assert outcome.payload["quotes"][0]["symbol"] == "BTCUSDT"


async def test_too_many_symbols_is_refused_before_the_work(registry):
    outcome = await registry.invoke("get_quote", {"symbols": [f"S{i}" for i in range(40)]})
    assert outcome.is_error
    assert "split the request" in outcome.payload["error"]


async def test_a_missing_argument_names_it(registry):
    outcome = await registry.invoke("get_quote", {})
    assert outcome.is_error
    assert "symbols" in outcome.payload["error"]


# -- get_alert_status ------------------------------------------------------


async def test_no_evaluated_alert_is_reported_as_unavailable_not_as_calm(
    conn: psycopg.AsyncConnection, registry
):
    """`available: false` and an empty list are opposite answers to "is anything
    wrong", and a bare empty list reads as the reassuring one."""
    await conn.execute("DELETE FROM outbox")
    await conn.execute("DELETE FROM alert_event")
    await conn.execute("DELETE FROM alert_state")

    outcome = await registry.invoke("get_alert_status", {})

    assert outcome.payload["available"] is False
    assert outcome.payload["alerts"] == []


async def test_an_alert_state_reaches_the_tool_with_its_reason(
    conn: psycopg.AsyncConnection, registry
):
    """The reason comes from the newest alert_event via a lateral join. Without it
    a state is a word with no explanation, and "why did I get this?" has no
    answer."""
    await conn.execute("DELETE FROM outbox")
    await conn.execute("DELETE FROM alert_event")
    await conn.execute("DELETE FROM alert_state")

    cur = await conn.execute("SELECT id, version FROM alert_rule WHERE is_current LIMIT 1")
    rule = await cur.fetchone()
    await conn.execute(
        """
        INSERT INTO alert_state (alert_rule_id, instrument_id, trading_day, state,
                                 fire_count_today)
        VALUES (%s, %s, current_date, 'FIRING', 1)
        """,
        (rule["id"], BTC),
    )
    await conn.execute(
        """
        INSERT INTO alert_event (alert_rule_id, rule_version, instrument_id,
                                from_state, to_state, reason, trace_id)
        VALUES (%s, %s, %s, 'PENDING', 'FIRING', 'sustain window elapsed', 'abc')
        """,
        (rule["id"], rule["version"], BTC),
    )

    outcome = await registry.invoke("get_alert_status", {})

    assert outcome.payload["available"] is True
    alert = outcome.payload["alerts"][0]
    assert alert["symbol"] == "BTCUSDT"
    assert alert["state"] == "FIRING"
    assert alert["last_reason"] == "sustain window elapsed"


async def test_an_insufficient_data_alert_does_not_count_as_answered(
    conn: psycopg.AsyncConnection, registry
):
    """An alert frozen in INSUFFICIENT_DATA is not a working alert. Counting it
    would let a wholly blind system report full coverage."""
    await conn.execute("DELETE FROM outbox")
    await conn.execute("DELETE FROM alert_event")
    await conn.execute("DELETE FROM alert_state")

    cur = await conn.execute("SELECT id FROM alert_rule WHERE is_current LIMIT 1")
    rule = await cur.fetchone()
    await conn.execute(
        """
        INSERT INTO alert_state (alert_rule_id, instrument_id, trading_day, state)
        VALUES (%s, %s, current_date, 'INSUFFICIENT_DATA')
        """,
        (rule["id"], BTC),
    )

    outcome = await registry.invoke("get_alert_status", {})
    assert outcome.payload["data_quality"]["coverage"] == "0/1"


async def test_the_tool_takes_no_user_id_argument(registry):
    """A user id the model could pass is a user id the model could get wrong. It
    comes from the run's own context, so reading another user's alerts on a
    hallucinated integer is not reachable."""
    definition = next(d for d in registry.definitions() if d["name"] == "get_alert_status")
    assert definition["input_schema"]["properties"] == {}
    assert definition["input_schema"]["additionalProperties"] is False
