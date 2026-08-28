"""The two tools against real Postgres and real Redis.

Unit tests cover the loop with a fake toolset; this covers the part a fake cannot:
that the SQL runs, that a Decimal from Redis crosses into JSON as a string, and
that the `as_of` and `data_quality` envelope says something true about data that
actually came from somewhere.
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


async def private_instrument(conn: psycopg.AsyncConnection) -> tuple[str, int]:
    """An instrument no streamer writes to, created inside the test's transaction.

    Two tests need one, for the same underlying reason: `get_quotes` now falls back
    to the last `minute_bar` close, so neither "there is no price at all" nor "the
    fallback returns *this* bar" is a state the seeded instruments can be put into.
    Both of them have thousands of bars on any machine that has run the streamer,
    and on a machine where the streamer is running *now* the newest bar is newer
    than anything a test could insert.

    So the setup that used to be "flush Redis" is now "own the instrument".
    Rolled back with the connection, like everything else here.
    """
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', 'TESTONLY', 'USD', 'created and rolled back by a test')
        RETURNING id
        """
    )
    row = await cur.fetchone()
    assert row is not None
    return "TESTONLY", row["id"]


async def test_a_missing_price_is_null_and_never_zero(
    registry, conn: psycopg.AsyncConnection
):
    """No Redis key and no bar, so there is no price at all. Zero would be a claim
    about the market; null is a claim about our knowledge, and only one of them is
    true."""
    symbol, _ = await private_instrument(conn)

    outcome = await registry.invoke("get_quote", {"symbols": [symbol]})

    quote = outcome.payload["quotes"][0]
    assert quote["price"] is None
    assert quote["freshness"] == "missing"
    assert quote["source"] is None
    assert "no last price" in quote["unavailable_reason"]
    assert outcome.payload["data_quality"]["coverage"] == "0/1"


async def test_a_cold_cache_falls_back_to_the_last_minute_bar(
    registry, conn: psycopg.AsyncConnection
):
    """The reason the fallback exists, against a real bar in a real table.

    The Redis key expires at `alert_max_age_seconds * 3` -- ninety seconds for
    crypto -- so this is not an edge case, it is what the display path sees two
    minutes after the streamer stops. `source` distinguishes it from a live tick,
    because a bar that closed twenty minutes ago and a tick from a second ago are
    different claims and the model is owed the difference.

    The bar is inserted here rather than relied upon, and against an instrument this
    test owns. On a fresh clone `minute_bar` is empty; on a machine with the
    streamer running, BTCUSDT's newest bar is newer than anything inserted here and
    would win. Either way the assertion would be about the machine.
    """
    symbol, instrument_id = await private_instrument(conn)
    bucket = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=20)
    await conn.execute(
        """
        INSERT INTO minute_bar (instrument_id, bucket, open, high, low, close,
                                volume, tick_count, src)
        VALUES (%s, %s, 61000, 61500, 60900, 61234.56, 12.5, 40, 'test')
        """,
        (instrument_id, bucket),
    )

    outcome = await registry.invoke("get_quote", {"symbols": [symbol]})

    quote = outcome.payload["quotes"][0]
    assert quote["price"] == "61234.56"
    assert quote["source"] == "last_bar"
    # Twenty minutes is past the 300s crypto display threshold and well inside the
    # hour after which no price is presented as current.
    assert quote["freshness"] == "stale"
    assert quote["as_of"] == bucket.isoformat()
    assert outcome.payload["data_quality"]["coverage"] == "1/1"


async def test_a_stale_price_is_labelled_and_still_returned(registry, redis_client: Redis):
    """`stale` is a display concept -- grey it out, still show it. This layer marks
    and reports; it never withholds. Withholding is what INSUFFICIENT_DATA does on
    the alerting side, and the two must not share a threshold table.

    Four hundred seconds, not the hundred and twenty this used to push. The age had
    to move because `stale` now derives from the *display* table (300s for crypto)
    rather than the alert table (30s), which is what `market.py`'s docstring said
    to do once the display table landed. At 120s this test would still have passed
    for the wrong reason under the old table and started failing under the new one
    -- the label moved, not the behaviour being asserted.
    """
    now = datetime.now(UTC)
    await push(redis_client, BTC, PRICE, now - timedelta(seconds=400))

    outcome = await registry.invoke("get_quote", {"symbols": ["BTCUSDT"]})

    quote = outcome.payload["quotes"][0]
    assert quote["stale"] is True
    assert quote["freshness"] == "stale"
    assert quote["price"] == "61250.1", "labelled, not withheld"
    assert "400s old" in quote["unavailable_reason"]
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


async def test_having_no_rules_at_all_is_reported_as_unavailable_not_as_calm(
    conn: psycopg.AsyncConnection, registry
):
    """`available: false` and an empty list are opposite answers to "is anything
    wrong", and a bare empty list reads as the reassuring one.

    `alert_rule` is deleted here, which it did not used to be. Unit 18 made this read
    rule-first, so `available` now means "this user has a rule" rather than "some rule
    has been evaluated" -- and deleting only the state leaves a rule that has never run,
    which is the case the test below covers and is emphatically not this one.
    """
    for table in ("outbox", "alert_event", "alert_state", "alert_rule"):
        await conn.execute(f"DELETE FROM {table}")  # noqa: S608  fixed names

    outcome = await registry.invoke("get_alert_status", {})

    assert outcome.payload["available"] is False
    assert outcome.payload["alerts"] == []


async def test_a_rule_that_has_never_been_evaluated_is_a_row_with_no_state(
    conn: psycopg.AsyncConnection, registry
):
    """The third answer the old two-way split could not give, and the one that matters.

    Before Unit 18 this read was state-first, so deleting `alert_state` made the seeded
    rule vanish from the result entirely and the tool reported `available: false` -- "you
    have no alerts" for a user who has one. Now the rule is a row whose `state` is null,
    which is **not** `OK`: "nothing is wrong" and "nothing has looked" are opposite
    answers, and only one of them is reassuring.

    `capability` is asserted alongside, because a null state with no reason beside it is
    exactly the shape a model invents around -- the same hazard the 32KB truncation cap
    exists for.
    """
    await conn.execute("DELETE FROM outbox")
    await conn.execute("DELETE FROM alert_event")
    await conn.execute("DELETE FROM alert_state")

    outcome = await registry.invoke("get_alert_status", {})

    assert outcome.payload["available"] is True
    alert = next(a for a in outcome.payload["alerts"] if a["symbol"] == "BTCUSDT")
    assert alert["state"] is None, "never evaluated, and that is not OK"
    assert alert["state"] != "OK"
    assert alert["capability"] == "evaluated", "the rule is evaluable; nothing has run yet"
    # The numerator is the claim; the denominator is however many rules the seed
    # happens to carry. It was pinned at "0/1" until migration 023 seeded a second
    # rule, which made a test about *nothing being answered* fail for a reason that
    # had nothing to do with it. Asserting the shape keeps the subject the subject.
    answered, _, total = outcome.payload["data_quality"]["coverage"].partition("/")
    assert answered == "0"
    assert int(total) == len(outcome.payload["alerts"])


async def test_an_alert_state_reaches_the_tool_with_its_reason(
    conn: psycopg.AsyncConnection, registry
):
    """The reason comes from the newest alert_event via a lateral join. Without it
    a state is a word with no explanation, and "why did I get this?" has no
    answer."""
    await conn.execute("DELETE FROM outbox")
    await conn.execute("DELETE FROM alert_event")
    await conn.execute("DELETE FROM alert_state")

    # By key, not `LIMIT 1`. Two rules are current -- one instrument-scoped and one
    # portfolio-scoped -- and an unordered LIMIT picked whichever id happened to sort
    # first, so this test was asserting about BTC only for as long as no migration wrote
    # the other rule a newer row. Migration 029 did exactly that.
    cur = await conn.execute(
        "SELECT id, version FROM alert_rule WHERE is_current AND rule_key = %s",
        ("btc-drawdown-dev",),
    )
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
    # Zero answered, whatever the seed's rule count is. See the note in
    # `test_a_rule_that_has_never_been_evaluated_is_a_row_with_no_state`.
    assert outcome.payload["data_quality"]["coverage"].startswith("0/")


async def test_the_tool_takes_no_user_id_argument(registry):
    """A user id the model could pass is a user id the model could get wrong. It
    comes from the run's own context, so reading another user's alerts on a
    hallucinated integer is not reachable."""
    definition = next(d for d in registry.definitions() if d["name"] == "get_alert_status")
    assert definition["input_schema"]["properties"] == {}
    assert definition["input_schema"]["additionalProperties"] is False


# -- the fourth pricing tier, and the ordering it needs -------------------------


async def insert_close(
    conn: psycopg.AsyncConnection, instrument_id: int, *, days_ago: int, close: str
) -> date:
    day = datetime.now(UTC).date() - timedelta(days=days_ago)
    await conn.execute(
        """
        INSERT INTO daily_bar (instrument_id, bar_date, adjust_kind, open, high, low,
                               close, volume, src, as_of)
        VALUES (%s, %s, 'raw', %s, %s, %s, %s, 100, 'test', %s)
        """,
        (
            instrument_id,
            day,
            close,
            close,
            close,
            close,
            datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
        ),
    )
    return day


async def insert_bar(
    conn: psycopg.AsyncConnection, instrument_id: int, *, minutes_ago: int, close: str
) -> datetime:
    bucket = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=minutes_ago)
    await conn.execute(
        """
        INSERT INTO minute_bar (instrument_id, bucket, open, high, low, close,
                                volume, tick_count, src)
        VALUES (%s, %s, %s, %s, %s, %s, 1, 1, 'test')
        """,
        (instrument_id, bucket, close, close, close, close),
    )
    return bucket


async def test_an_instrument_with_only_a_daily_bar_prices_from_the_settled_close(
    registry, conn: psycopg.AsyncConnection
):
    """Most of a diverse portfolio is in this state whenever the market is shut.
    Before the fourth tier it read `missing` and nothing could be valued."""
    symbol, instrument_id = await private_instrument(conn)
    day = await insert_close(conn, instrument_id, days_ago=1, close="190.25")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["price"] == "190.25"
    assert quote["source"] == "daily_close"
    assert quote["freshness"] == "stale", "never fresh; a close is settled, not current"
    assert quote["unavailable_reason"] == f"the close of {day.isoformat()}"


async def test_an_aged_minute_bar_does_not_shadow_the_settled_close(
    registry, conn: psycopg.AsyncConnection
):
    """The tiers are not a strict order, and this is the case that proves it.

    A three-hour-old minute bar is past the hour after which no price is presented
    as current, so taking it would refuse the row -- while the close beside it would
    have been valued. A stopped streamer leaves exactly this state behind, which is
    the state the fourth tier exists for, so an aged bar must not win.

    `days_ago=2` rather than 1, and that is what makes this test discriminating.
    A close carries `23:59:59` of its own date, so with yesterday's close the bar is
    the *older* of the two for the first three hours of any UTC day -- and an
    implementation that simply preferred the newer `as_of` passed here, at 02:00,
    while breaking the other twenty-one hours. Two days back, the bar is always
    newer, so the assertion is about the rule rather than about the clock.
    """
    symbol, instrument_id = await private_instrument(conn)
    await insert_bar(conn, instrument_id, minutes_ago=180, close="61000")
    day = await insert_close(conn, instrument_id, days_ago=2, close="64532.10")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["source"] == "daily_close"
    assert quote["price"] == "64532.1"
    assert quote["unavailable_reason"] == f"the close of {day.isoformat()}"


async def test_a_refused_quote_quotes_the_threshold_that_refused_it(
    registry, conn: psycopg.AsyncConnection
):
    """Two sentences, not one, and this is the half `get_quotes` was missing.

    `age_phrase` names the *stale* threshold, which is 600s for an equity -- so a row
    dropped at the 3600s mark reported "past the 600s threshold for XNAS" and sent a
    reader to the wrong constant. `valuation._price_for` has said the right thing
    since Unit 11 part 4; this producer did not, and one price described two ways by
    two producers is what the cross-block table exists to stop.
    """
    symbol, instrument_id = await private_instrument(conn)
    await insert_bar(conn, instrument_id, minutes_ago=180, close="61000")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["freshness"] == "unavailable"
    assert "3600s mark" in quote["unavailable_reason"]
    assert "threshold" not in quote["unavailable_reason"], "that is the stale sentence"


async def test_a_close_past_its_window_says_so_rather_than_naming_the_session(
    registry, conn: psycopg.AsyncConnection
):
    """"the close of 2026-02-01" is true and does not say it was refused. A refusal
    has to state that it is one."""
    symbol, instrument_id = await private_instrument(conn)
    day = await insert_close(conn, instrument_id, days_ago=30, close="190.25")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["freshness"] == "unavailable"
    assert quote["unavailable_reason"] == (
        f"the close of {day.isoformat()}, more than 14 days ago"
    )


async def test_where_neither_price_can_be_valued_the_newer_one_is_shown(
    registry, conn: psycopg.AsyncConnection
):
    """Both are past presenting as current, so nothing is valued either way and the
    only question is which price the "last known X at T" sentence names. A close from
    beyond CLOSE_MAX_AGE_DAYS has no claim over a bar from this morning."""
    symbol, instrument_id = await private_instrument(conn)
    bucket = await insert_bar(conn, instrument_id, minutes_ago=180, close="61000")
    await insert_close(conn, instrument_id, days_ago=30, close="64532.10")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["source"] == "last_bar"
    assert quote["price"] == "61000"
    assert quote["freshness"] == "unavailable", "still refused; only the price shown changed"
    assert quote["as_of"] == bucket.isoformat()


async def test_a_recent_minute_bar_still_beats_the_close(
    registry, conn: psycopg.AsyncConnection
):
    """The other side of the same rule. Twenty minutes old is stale and shown; a bar
    from today is a better answer than yesterday's close, and demoting every bar
    would throw away the fresher number."""
    symbol, instrument_id = await private_instrument(conn)
    await insert_bar(conn, instrument_id, minutes_ago=20, close="61234.56")
    await insert_close(conn, instrument_id, days_ago=1, close="64532.10")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["source"] == "last_bar"
    assert quote["price"] == "61234.56"


async def test_an_aged_bar_is_still_used_when_there_is_no_close(
    registry, conn: psycopg.AsyncConnection
):
    """Demoted, not dropped. The third display tier prints "last known X at T", so
    it needs an X -- and an instrument with no daily source has only this."""
    symbol, instrument_id = await private_instrument(conn)
    bucket = await insert_bar(conn, instrument_id, minutes_ago=180, close="61000")

    quote = (await registry.invoke("get_quote", {"symbols": [symbol]})).payload["quotes"][0]

    assert quote["source"] == "last_bar"
    assert quote["price"] == "61000"
    assert quote["freshness"] == "unavailable"
    assert quote["as_of"] == bucket.isoformat()
