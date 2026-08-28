"""The alert path against real Postgres and real Redis.

Unit tests cover the state machine; this file covers everything the machine is
not allowed to know. What is actually being checked is that four pieces written
separately agree: the seeded rule in migration 016, the SQL in `store/alerts.py`,
the last price the streamer writes to Redis, and the transaction boundary that
makes an `alert_event` and its `outbox` row commit together.

Every test rolls back, so the seeded rule is read but never modified.

The reference price is written by the fixture rather than read from migration
016's seeded row. Unit 11's poller overwrites that row with the real close, so a
test leaning on 61250.10 passed until the day daily bars landed and then reported
a 10.78% drawdown where it expected 6%. Same lesson Unit 8 paid for: a contract
test reading rows another process writes depends on state it cannot see.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.domain import calendar_data, staleness
from app.domain.alert_engine import State
from app.domain.ticks import MinuteBar, Tick
from app.services import alerts, partitions
from app.store import bars as bar_store
from app.store import lastprice
from app.tracing import new_traceparent

# The reference these tests measure against. Written by `clean_alerts`, not read
# from the seed -- see the module docstring.
REFERENCE = Decimal("61250.10")
# 6% below it, comfortably past the seeded 5% threshold.
BREACHED = Decimal("57575.09")
# Inside the hysteresis band's far side: a 3% drawdown is below 5% - 1%.
RECOVERED = Decimal("59412.60")

INSTRUMENT_ID = 2
TTL = 300


@pytest_asyncio.fixture
async def clean_alerts(conn: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """Start from no alert history, without touching what is committed.

    These tests assert on whole-table contents, and a developer with the compose
    stack up has a worker committing `alert_state` rows every minute. Rolling
    back is not enough on its own: rollback undoes what the test wrote, it does
    not hide what somebody else already committed.

    Deleting inside the test's own transaction does hide it -- the rows are gone
    from this transaction's view and come back when it rolls back. That also
    makes the precondition explicit, which the first version of these tests left
    implicit and got away with only because no worker was running.

    Order is the foreign-key order: outbox points at alert_event.

    The reference price is pinned here for the same reason and by the same
    mechanism. `daily_bar` now has a real writer, so whatever `close_before`
    finds depends on when the poller last ran; deleting and re-inserting inside
    this transaction makes the number the test measures against its own.
    """
    for table in ("outbox", "alert_event", "alert_state"):
        await conn.execute(f"DELETE FROM {table}")  # noqa: S608  fixed names

    await conn.execute("DELETE FROM daily_bar WHERE instrument_id = %s", (INSTRUMENT_ID,))
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    await conn.execute(
        """
        INSERT INTO daily_bar
            (instrument_id, bar_date, adjust_kind, open, high, low, close, src, as_of)
        VALUES (%s, %s, 'raw', %s, %s, %s, %s, 'test', %s)
        """,
        (
            INSTRUMENT_ID,
            yesterday,
            REFERENCE,
            REFERENCE,
            REFERENCE,
            REFERENCE,
            datetime.now(UTC),
        ),
    )
    return conn


async def push(client: Redis, price: Decimal, at: datetime) -> None:
    stored = await lastprice.put(
        client,
        Tick(instrument_id=INSTRUMENT_ID, price=price, as_of=at, src="test"),
        TTL,
    )
    assert stored, "the CAS refused the tick; the test's timestamps are not increasing"


async def outbox_rows(conn: psycopg.AsyncConnection) -> list[dict]:
    cur = await conn.execute(
        "SELECT id, dedup_key, state, payload, alert_event_id FROM outbox ORDER BY id"
    )
    return await cur.fetchall()


async def events(conn: psycopg.AsyncConnection) -> list[dict]:
    cur = await conn.execute(
        "SELECT from_state, to_state, observed_price, observed_metric, reason, trace_id "
        "FROM alert_event ORDER BY id"
    )
    return await cur.fetchall()


async def state_of(conn: psycopg.AsyncConnection) -> dict | None:
    cur = await conn.execute(
        "SELECT state, condition_met_since, fire_count_today, last_notified_metric "
        "FROM alert_state WHERE instrument_id = %s",
        (INSTRUMENT_ID,),
    )
    return await cur.fetchone()


@pytest.mark.asyncio
async def test_the_seeded_rule_is_found_with_its_instrument(conn: psycopg.AsyncConnection):
    """The fan-out. alert_rule has no instrument_id, so a rule reaches an
    instrument only through the T1 watchlist -- and if that join is wrong the
    whole path evaluates nothing and reports success."""
    from app.store import alerts as alert_store

    targets = await alert_store.minute_rule_targets(conn)
    assert [(t.rule_key, t.instrument_id) for t in targets] == [("btc-drawdown-dev", INSTRUMENT_ID)]
    assert targets[0].exchange == "CRYPTO"
    assert targets[0].user_email


@pytest.mark.asyncio
async def test_the_threshold_is_read_as_a_decimal_not_a_float(conn: psycopg.AsyncConnection):
    """jsonb comes back through json.loads, which makes every number a float.
    0.05 survives that; a threshold like 0.07 does not, and the drift is
    invisible until a price lands exactly on the boundary."""
    from app.services.alerts import _load_spec
    from app.store import alerts as alert_store

    target = (await alert_store.minute_rule_targets(conn))[0]
    spec = _load_spec(target.spec_json)
    assert isinstance(spec["threshold_pct"], Decimal)
    assert spec["threshold_pct"] == Decimal("0.05")


@pytest.mark.asyncio
async def test_a_cold_redis_is_insufficient_data_not_a_price_of_zero(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The invariant applied to infrastructure. Nothing was pushed, so there is
    no last price at all."""
    result = await alerts.evaluate(conn, redis_client, new_traceparent())

    assert result.evaluated == 1
    assert result.insufficient == 1
    assert (await state_of(conn))["state"] == State.INSUFFICIENT_DATA
    assert await outbox_rows(conn) == []
    assert "no last price" in (await events(conn))[0]["reason"]


@pytest.mark.asyncio
async def test_a_stale_price_is_insufficient_data(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """CRYPTO tolerates 30 seconds. A quote older than that is fine to display
    and unacceptable to alert on, which is why staleness.py holds two tables."""
    now = datetime.now(UTC)
    await push(redis_client, BREACHED, now - timedelta(seconds=120))

    await alerts.evaluate(conn, redis_client, new_traceparent(), now=now)

    assert (await state_of(conn))["state"] == State.INSUFFICIENT_DATA
    reason = (await events(conn))[0]["reason"]
    assert "120s old" in reason and "30s alert threshold" in reason
    assert await outbox_rows(conn) == []


@pytest.mark.asyncio
async def test_the_full_cycle_sends_exactly_one_mail(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The walking-skeleton acceptance, in miniature and without the containers.

    Four evaluations: the condition is met, the sustain window elapses and one
    mail is queued, the same minute is evaluated again and no second mail
    appears, then the price recovers past the hysteresis band and the alert
    resolves silently.
    """
    trace = new_traceparent()
    t0 = datetime.now(UTC)

    await push(redis_client, BREACHED, t0)
    first = await alerts.evaluate(conn, redis_client, trace, now=t0)
    assert first.transitions == 1 and first.notifications == 0
    assert (await state_of(conn))["state"] == State.PENDING

    t1 = t0 + timedelta(seconds=60)
    await push(redis_client, BREACHED, t1)
    second = await alerts.evaluate(conn, redis_client, trace, now=t1)
    assert second.notifications == 1
    assert (await state_of(conn))["state"] == State.FIRING
    assert len(await outbox_rows(conn)) == 1

    # A re-run of the same evaluation. At-least-once delivery means this really
    # happens: the runner can crash after the handler's work and before the
    # commit, and the reaper re-queues the job.
    t2 = t1 + timedelta(seconds=1)
    await push(redis_client, BREACHED, t2)
    third = await alerts.evaluate(conn, redis_client, trace, now=t2)
    assert third.notifications == 0
    assert len(await outbox_rows(conn)) == 1, "dedup_key did not suppress the replay"

    t3 = t2 + timedelta(seconds=60)
    await push(redis_client, RECOVERED, t3)
    fourth = await alerts.evaluate(conn, redis_client, trace, now=t3)
    assert fourth.transitions == 1 and fourth.notifications == 0
    assert (await state_of(conn))["state"] == State.RESOLVED
    assert len(await outbox_rows(conn)) == 1, "recovery sent a second mail"

    assert [(e["from_state"], e["to_state"]) for e in await events(conn)] == [
        (State.OK, State.PENDING),
        (State.PENDING, State.FIRING),
        (State.FIRING, State.RESOLVED),
    ]


@pytest.mark.asyncio
async def test_the_mail_points_back_at_the_transition_that_caused_it(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """outbox.alert_event_id is what makes "why did I get this?" answerable.
    Without it a mail in the inbox has no link to a state change."""
    trace = new_traceparent()
    t0 = datetime.now(UTC)
    await push(redis_client, BREACHED, t0)
    await alerts.evaluate(conn, redis_client, trace, now=t0)
    t1 = t0 + timedelta(seconds=60)
    await push(redis_client, BREACHED, t1)
    await alerts.evaluate(conn, redis_client, trace, now=t1)

    mail = (await outbox_rows(conn))[0]
    cur = await conn.execute(
        "SELECT from_state, to_state, trace_id FROM alert_event WHERE id = %s",
        (mail["alert_event_id"],),
    )
    event = await cur.fetchone()
    assert (event["from_state"], event["to_state"]) == (State.PENDING, State.FIRING)
    assert event["trace_id"] == trace.split("-")[1]


@pytest.mark.asyncio
async def test_the_mail_body_is_complete_when_it_is_written(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """`rendered` has to be sendable on its own. The narrative job is allowed to
    fail, and a risk notification must never depend on it.

    `narrative_status` reads `pending` since Unit 28, not `skipped`: a job is
    queued now, and the two words are the difference between "a paragraph is
    coming" and "nothing will be attempted". The body is asserted complete
    anyway, which is the claim that has to survive either way."""
    trace = new_traceparent()
    t0 = datetime.now(UTC)
    await push(redis_client, BREACHED, t0)
    await alerts.evaluate(conn, redis_client, trace, now=t0)
    t1 = t0 + timedelta(seconds=60)
    await push(redis_client, BREACHED, t1)
    await alerts.evaluate(conn, redis_client, trace, now=t1)

    row = (await outbox_rows(conn))[0]
    payload = row["payload"]
    assert payload["narrative_status"] == "pending"
    assert "BTCUSDT" in payload["subject"]
    assert "BTCUSDT" in payload["rendered"]
    assert "57575.09" in payload["rendered"]
    assert payload["to"]

    # The enrichment job is written by the same transaction as the mail, so it
    # is visible on this connection before any commit. A sweep that looked for
    # un-enriched rows afterwards could not make that claim.
    cur = await conn.execute(
        "SELECT payload FROM job WHERE kind = 'enrich_alert_narrative' "
        "AND idempotency_key = %s",
        (f"outbox:{row['id']}",),
    )
    queued = await cur.fetchall()
    assert len(queued) == 1
    assert queued[0]["payload"]["outbox_id"] == row["id"]


@pytest.mark.asyncio
async def test_the_observed_numbers_land_in_the_event_row(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """alert_event is what a report and an eval replay read three months later.
    A transition with no numbers on it cannot explain itself."""
    t0 = datetime.now(UTC)
    await push(redis_client, BREACHED, t0)
    await alerts.evaluate(conn, redis_client, new_traceparent(), now=t0)

    event = (await events(conn))[0]
    assert event["observed_price"] == BREACHED

    # Not a tidy 0.06. An exact 6% drawdown would be 57575.094, and BREACHED is
    # half a cent above it, so the true ratio is 0.0600000734... The stored
    # value is that number cut to the `ratio` DOMAIN's numeric(12,8), which is
    # the only rounding anywhere on the path. Asserting the tidy number instead
    # would have been asserting that something quietly rounded for us.
    assert event["observed_metric"] == Decimal("0.06000007")


# The seeded rule is on BTCUSDT, and CRYPTO trades every day -- so a bar dated N
# days back has exactly N-1 sessions strictly after it. That arithmetic is
# written out rather than hidden in a helper, because it is the one place the
# unit of the limit is visible from here: on a continuous venue a session count
# and a calendar-day count differ only by this offset, and the two cannot be told
# apart at all. What proves the unit really changed is `tests/session_cases.py`,
# where Shanghai's Spring Festival week is five weekdays and zero sessions.
ON_THE_LIMIT = staleness.REFERENCE_MAX_MISSED_SESSIONS + 1
OVER_THE_LIMIT = ON_THE_LIMIT + 1


async def redate_reference(conn: psycopg.AsyncConnection, days_ago: int) -> None:
    """Move the fixture's reference bar back, keeping its price.

    The age is what these two tests vary, so it is the only thing that moves.
    `clean_alerts` has already deleted every other bar for this instrument, so
    `close_before` finds this row and no other.
    """
    await conn.execute("DELETE FROM daily_bar WHERE instrument_id = %s", (INSTRUMENT_ID,))
    bar_date = datetime.now(UTC).date() - timedelta(days=days_ago)
    await conn.execute(
        """
        INSERT INTO daily_bar
            (instrument_id, bar_date, adjust_kind, open, high, low, close, src, as_of)
        VALUES (%s, %s, 'raw', %s, %s, %s, %s, 'test', %s)
        """,
        (INSTRUMENT_ID, bar_date, REFERENCE, REFERENCE, REFERENCE, REFERENCE, datetime.now(UTC)),
    )


@pytest.mark.asyncio
async def test_a_reference_bar_past_the_age_limit_is_insufficient_data(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The branch that catches a dead `daily_bars` poller, and nothing exercised it.

    It is the one refusal on this path that is about *our* pipeline rather than
    about the market: the price is fresh, the reference exists, the drawdown is a
    real 6% -- and the answer is still INSUFFICIENT_DATA, because a reference
    nobody has refreshed for weeks is not a reference. Without this test the
    branch could be deleted and every other test here would stay green.
    """
    now = datetime.now(UTC)
    await redate_reference(conn, days_ago=OVER_THE_LIMIT)
    await push(redis_client, BREACHED, now)

    result = await alerts.evaluate(conn, redis_client, new_traceparent(), now=now)

    assert result.insufficient == 1
    assert (await state_of(conn))["state"] == State.INSUFFICIENT_DATA
    assert await outbox_rows(conn) == []
    reason = (await events(conn))[0]["reason"]
    assert "trading sessions after it" in reason
    assert f"{staleness.REFERENCE_MAX_MISSED_SESSIONS}-session limit" in reason


@pytest.mark.asyncio
async def test_a_reference_bar_on_the_limit_is_still_used(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The other side of the boundary, because a limit tested from one side only
    pins the message and not the comparison. The refusal is `>`, so a reference
    exactly on the limit still produces a reading -- and the 6% drawdown that the
    test above had and could not use arrives here as PENDING.

    One day between the two cases, which is what makes them a boundary rather
    than two points."""
    now = datetime.now(UTC)
    await redate_reference(conn, days_ago=ON_THE_LIMIT)
    await push(redis_client, BREACHED, now)

    result = await alerts.evaluate(conn, redis_client, new_traceparent(), now=now)

    assert result.insufficient == 0
    assert (await state_of(conn))["state"] == State.PENDING
    assert "reference bar" not in (await events(conn))[0]["reason"]


# The equity already on this file's T1 path, from the Unit 26a-2 case below.
# Its exchange is what makes the reference-coverage branch reachable at all: on a
# continuous venue there is no `valid_from` to fall off the start of.
EQUITY_ID = 1


@pytest.mark.asyncio
async def test_a_reference_older_than_the_capture_is_refused_not_guessed(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The adversarial case for the branch Unit 26b added.

    Counting sessions means the reference's own day has to be inside the captured
    calendar, and unlike the target's day nothing checks that beforehand --
    `evaluability` settles the *target*, which is today and is covered. A bar
    from before the capture starts is the one input that reaches the counter and
    cannot be counted.

    The failure this rules out is the tempting one: falling back to a calendar-day
    subtraction, which would answer with a number derived from a rule the unit
    just replaced, on the only input where the two rules cannot both be right.

    **Two days before `valid_from`, not one, and the first attempt at this test
    got it wrong.** The count starts the day *after* the reference, so a bar dated
    `valid_from - 1` has a countable range and comes back with a number -- 751
    sessions, refused for being over the limit rather than for being uncountable.
    The uncountable set is one day narrower than "before the capture", which is
    right and is not obvious from reading the call.
    """
    now = datetime.now(UTC)
    valid_from = calendar_data.VALID_FROM["ARCX"]
    before_the_capture = valid_from - timedelta(days=2)

    await conn.execute(
        """
        INSERT INTO watchlist (user_id, instrument_id, tier) VALUES (1, %s, 'position')
        ON CONFLICT (user_id, instrument_id) DO UPDATE SET tier = 'position'
        """,
        (EQUITY_ID,),
    )
    # The partition may predate anything this database has been asked to store.
    # Created in the test's own transaction, which rolls back with everything
    # else -- the commit-first rule in `services/partitions` is about concurrent
    # writers, not about create-then-insert inside one transaction.
    await partitions.ensure_months(conn, "daily_bar", before_the_capture, valid_from)

    async def reason_for(bar_date: date) -> str:
        await conn.execute("DELETE FROM daily_bar WHERE instrument_id = %s", (EQUITY_ID,))
        await conn.execute("DELETE FROM alert_event WHERE instrument_id = %s", (EQUITY_ID,))
        await conn.execute("DELETE FROM alert_state WHERE instrument_id = %s", (EQUITY_ID,))
        await conn.execute(
            """
            INSERT INTO daily_bar
                (instrument_id, bar_date, adjust_kind, open, high, low, close, src, as_of)
            VALUES (%s, %s, 'raw', %s, %s, %s, %s, 'test', %s)
            """,
            (EQUITY_ID, bar_date, REFERENCE, REFERENCE, REFERENCE, REFERENCE, now),
        )
        stored = await lastprice.put(
            redis_client, Tick(instrument_id=EQUITY_ID, price=BREACHED, as_of=now, src="test"), TTL
        )
        assert stored, "the CAS refused the tick"
        await alerts.evaluate(conn, redis_client, new_traceparent(), now=now)
        cur = await conn.execute(
            "SELECT reason FROM alert_event WHERE instrument_id = %s ORDER BY id", (EQUITY_ID,)
        )
        return (await cur.fetchone())["reason"]

    uncountable = await reason_for(before_the_capture)
    assert "older than the captured calendar reaches" in uncountable
    # No number at all, because a calendar-day fallback is exactly what this
    # branch exists to refuse. Asserting the absence keeps the test about the
    # refusal rather than about the wording.
    assert "sessions after it" not in uncountable

    # One day later the range starts on `valid_from` itself, so it is countable
    # and comes back refused for a different, honest reason.
    countable = await reason_for(valid_from - timedelta(days=1))
    assert "sessions after it" in countable


# -- ref='day_open' ---------------------------------------------------------
#
# The second of the four `drawdown_from_ref` references. Its reference lives in
# `minute_bar` rather than `daily_bar`, so the failure modes are different ones:
# not "the reference is stale" but "the reference is not an opening price".
#
# A fixed day in the past, not today. Nothing on this path checks a reference
# against the wall clock -- the range is closed on one day, so the reference-age
# rule has nothing to guard -- and pinning the day makes the tests independent of what
# time they run at. `prev_close` could not do this.
DAY_START = datetime(2026, 8, 5, 0, 0, tzinfo=UTC)
MID_SESSION = DAY_START + timedelta(hours=2)

# Migration 029's account, because this fixture replaces migration 016's rule and an
# instrument-scoped spec without one is refused by `_account_of` before any read.
DAY_OPEN_SPEC = {
    "type": "drawdown_from_ref",
    "account_id": 3,
    "ref": "day_open",
    "threshold_pct": 0.05,
    "sustain_seconds": 60,
    "hysteresis_pct": 0.01,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}


@pytest_asyncio.fixture
async def day_open_rule(clean_alerts: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """Replace the seeded prev_close rule with a day_open one, in-transaction.

    `is_current = false` rather than a DELETE: it is the mechanism the schema
    already uses to retire a rule version, and it avoids reaching around the
    foreign keys that point at the seeded row. Both come back on rollback.
    """
    conn = clean_alerts
    await conn.execute("UPDATE alert_rule SET is_current = false")
    await conn.execute(
        "INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec) "
        "VALUES (1, 'btc-day-open-test', 1, true, %s::jsonb)",
        (json.dumps(DAY_OPEN_SPEC),),
    )
    return conn


async def write_first_bar(conn: psycopg.AsyncConnection, at: datetime, open_: Decimal) -> None:
    await bar_store.upsert_minute_bars(
        conn,
        [
            MinuteBar(
                instrument_id=INSTRUMENT_ID,
                bucket=at,
                open=open_,
                high=open_,
                low=open_,
                close=open_,
                volume=None,
                tick_count=1,
                src="test",
            )
        ],
    )


@pytest.mark.asyncio
async def test_a_day_open_rule_measures_against_the_first_bar_of_the_day(
    day_open_rule: psycopg.AsyncConnection, redis_client: Redis
):
    """The whole point of the reference: today's move, against today's open."""
    conn = day_open_rule
    await write_first_bar(conn, DAY_START, REFERENCE)

    await push(redis_client, BREACHED, MID_SESSION)
    await alerts.evaluate(conn, redis_client, new_traceparent(), now=MID_SESSION)
    assert (await state_of(conn))["state"] == State.PENDING

    later = MID_SESSION + timedelta(seconds=60)
    await push(redis_client, BREACHED, later)
    second = await alerts.evaluate(conn, redis_client, new_traceparent(), now=later)

    assert second.notifications == 1
    assert (await state_of(conn))["state"] == State.FIRING
    assert (await events(conn))[-1]["observed_metric"] == Decimal("0.06000007")


@pytest.mark.asyncio
async def test_a_first_bar_that_starts_late_is_not_an_opening_price(
    day_open_rule: psycopg.AsyncConnection, redis_client: Redis
):
    """A streamer started at 06:00 leaves the day's earliest bar at 06:00.

    Its open is a mid-session price, and measuring a "day move" against it would
    be wrong while looking entirely healthy -- nothing in the row says it is not
    the open. INSUFFICIENT_DATA rather than a number, and the reason has to name
    the lateness or an operator cannot tell it from a dead feed.
    """
    conn = day_open_rule
    await write_first_bar(conn, DAY_START + timedelta(hours=6), REFERENCE)

    moment = DAY_START + timedelta(hours=8)
    await push(redis_client, BREACHED, moment)
    result = await alerts.evaluate(conn, redis_client, new_traceparent(), now=moment)

    assert result.insufficient == 1
    assert (await state_of(conn))["state"] == State.INSUFFICIENT_DATA
    assert "360m in" in (await events(conn))[0]["reason"]
    assert await outbox_rows(conn) == []


@pytest.mark.asyncio
async def test_no_bar_yet_today_is_insufficient_data_not_yesterdays_open(
    day_open_rule: psycopg.AsyncConnection, redis_client: Redis
):
    """True for the first minute of every UTC day: the accumulator is still
    holding the 00:00 bucket. Reaching back a day would report the wrong day's
    move, so absent stays absent."""
    conn = day_open_rule
    await write_first_bar(conn, DAY_START - timedelta(hours=1), REFERENCE)

    await push(redis_client, BREACHED, MID_SESSION)
    result = await alerts.evaluate(conn, redis_client, new_traceparent(), now=MID_SESSION)

    assert result.insufficient == 1
    assert "no minute bar on this trading day yet" in (await events(conn))[0]["reason"]


@pytest.mark.asyncio
async def test_day_open_reaches_the_engine_on_a_venue_with_sessions(
    day_open_rule: psycopg.AsyncConnection, redis_client: Redis
):
    """The behaviour change Unit 26a-2 exists for, at the evaluator.

    Instrument 1 is AAPL on XNAS. Until `market_clock` landed, `day_open` was
    refused there outright -- the UTC day's first bar is not the session open and
    nothing could say what was -- so it was counted `unsupported` and left no
    state row.

    It is now evaluated. The session is read from the capture, no bar exists
    inside it, and the honest answer is INSUFFICIENT_DATA: the code can do this
    and the data is missing. That is the opposite classification from before and
    it is the correct one -- `unsupported` says "wait for somebody to write code",
    and the code is written.

    Note which session it reads. `MID_SESSION` is 02:00Z, hours before the US
    open, so `trading_day_of` walks back to the previous session rather than
    reaching for a day that has not started. A UTC-date reading would have asked
    about a session still in the future.
    """
    conn = day_open_rule
    # `ON CONFLICT` because this states a precondition rather than assuming one.
    # A bare INSERT passed only while nothing else had ever put instrument 1 on
    # user 1's watchlist, which stopped being true the moment a demo portfolio was
    # seeded -- and a contract test that depends on the *absence* of a row outside
    # its control is depending on something it cannot see.
    await conn.execute(
        """
        INSERT INTO watchlist (user_id, instrument_id, tier) VALUES (1, 1, 'position')
        ON CONFLICT (user_id, instrument_id) DO UPDATE SET tier = 'position'
        """
    )
    await write_first_bar(conn, DAY_START, REFERENCE)
    await push(redis_client, BREACHED, MID_SESSION)

    result = await alerts.evaluate(conn, redis_client, new_traceparent(), now=MID_SESSION)

    # Both T1 instruments now reach the engine, where one of them used to be
    # turned away before it got there.
    assert (result.evaluated, result.unsupported) == (2, 0)

    cur = await conn.execute("SELECT instrument_id, state FROM alert_state ORDER BY instrument_id")
    rows = {r["instrument_id"]: r["state"] for r in await cur.fetchall()}
    assert set(rows) == {1, INSTRUMENT_ID}
    assert rows[1] == "INSUFFICIENT_DATA", (
        "a covered venue with no bar in its session is missing data, not missing code"
    )


@pytest.mark.asyncio
async def test_recovery_from_insufficient_data_returns_to_pending(
    clean_alerts: psycopg.AsyncConnection, conn: psycopg.AsyncConnection, redis_client: Redis
):
    """The absorbing-state behaviour, through the database rather than in
    memory: the sustain timer has to survive a round trip through Postgres."""
    trace = new_traceparent()
    t0 = datetime.now(UTC)

    await push(redis_client, BREACHED, t0)
    await alerts.evaluate(conn, redis_client, trace, now=t0)
    assert (await state_of(conn))["state"] == State.PENDING
    started = (await state_of(conn))["condition_met_since"]

    # The feed goes quiet: the same tick is now too old to use.
    await alerts.evaluate(conn, redis_client, trace, now=t0 + timedelta(seconds=90))
    assert (await state_of(conn))["state"] == State.INSUFFICIENT_DATA
    assert (await state_of(conn))["condition_met_since"] == started

    t2 = t0 + timedelta(seconds=120)
    await push(redis_client, BREACHED, t2)
    await alerts.evaluate(conn, redis_client, trace, now=t2)
    row = await state_of(conn)
    assert row["state"] == State.PENDING
    assert row["condition_met_since"] == started, "the sustain timer was reset by the outage"


# -- cost_basis: the reference that depends on which account is asking ------------

COST_BASIS_SPEC = {
    "type": "drawdown_from_ref",
    "account_id": 0,  # replaced per rule below
    "ref": "cost_basis",
    "threshold_pct": 0.20,
    "sustain_seconds": 0,
    "hysteresis_pct": 0.01,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}

CHEAP_ACCOUNT = 2
DEAR_ACCOUNT = 3


async def cost_basis_rule(conn: psycopg.AsyncConnection, key: str, account_id: int) -> int:
    """One cost_basis rule for one account, replacing the seeded rule for this test."""
    cur = await conn.execute(
        "INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec) "
        "VALUES (1, %s, 1, true, %s::jsonb) RETURNING id",
        (key, json.dumps({**COST_BASIS_SPEC, "account_id": account_id})),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


async def buy(
    conn: psycopg.AsyncConnection, account_id: int, qty: str, price: str
) -> int:
    cur = await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, currency, source, external_id)
        VALUES (1, %s, %s, 'buy', current_date - 10, %s, %s, 'USD', 'manual', %s)
        RETURNING id
        """,
        (account_id, INSTRUMENT_ID, qty, price, f"cb-{account_id}-{qty}-{price}"),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


@pytest_asyncio.fixture
async def two_costs(clean_alerts: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """The same instrument at two different average costs, one per account.

    The seeded ledger is cleared for this instrument inside the transaction, for
    `clean_alerts`' reason one table over: the numbers this test measures against have
    to be its own, not whatever the demo fixture happens to hold today.
    """
    conn = clean_alerts
    await conn.execute("UPDATE alert_rule SET is_current = false")
    await conn.execute(
        "DELETE FROM txn WHERE user_id = 1 AND instrument_id = %s", (INSTRUMENT_ID,)
    )
    await buy(conn, CHEAP_ACCOUNT, "1", "100")
    await buy(conn, DEAR_ACCOUNT, "1", "200")
    return conn


async def states_by_rule(conn: psycopg.AsyncConnection) -> dict[int, str]:
    cur = await conn.execute("SELECT alert_rule_id, state FROM alert_state")
    return {r["alert_rule_id"]: r["state"] for r in await cur.fetchall()}


@pytest.mark.asyncio
async def test_two_accounts_holding_one_instrument_reach_two_verdicts(
    two_costs: psycopg.AsyncConnection, redis_client: Redis
):
    """The whole reason the account dimension and this reference landed together.

    With `prev_close` or `day_open` the reference is a price, so a rule fires at the same
    instant under every account and the dimension is a label. Cost is folded per account,
    so one price gives two answers: 90 against an average of 100 is a 10% drawdown and
    against 200 it is 55%. At a 20% threshold exactly one of them fires, and which one is
    the assertion -- both firing, or neither, would both be a fold that ignored the
    account.
    """
    cheap = await cost_basis_rule(two_costs, "cb-cheap", CHEAP_ACCOUNT)
    dear = await cost_basis_rule(two_costs, "cb-dear", DEAR_ACCOUNT)
    t0 = datetime.now(UTC)
    await push(redis_client, Decimal("90"), t0)
    # Twice, for the reason every firing test here does it: the first evaluation records
    # `condition_met_since` and the second is what finds the sustain window elapsed.
    await alerts.evaluate(two_costs, redis_client, new_traceparent(), now=t0)
    result = await alerts.evaluate(
        two_costs, redis_client, new_traceparent(), now=t0 + timedelta(seconds=1)
    )

    # Both were read -- asserted, because "no row" below has to mean OK and not skipped.
    assert result.evaluated == 2
    states = await states_by_rule(two_costs)
    assert states[dear] == State.FIRING.value
    assert dear in states and cheap not in states, "OK writes no row; a transition does"


@pytest.mark.asyncio
async def test_an_account_holding_none_of_it_is_insufficient_data_not_a_total_loss(
    two_costs: psycopg.AsyncConnection, redis_client: Redis
):
    """A closed position keeps a real `avg_cost`, and that is the trap.

    Folding to zero quantity leaves an average behind, so comparing a live price against
    it would report a drawdown about a holding that does not exist -- and at any price
    below the old average it would fire. Missing is not zero, one layer in from where
    this codebase usually states it.
    """
    await two_costs.execute(
        "DELETE FROM txn WHERE user_id = 1 AND account_id = %s", (DEAR_ACCOUNT,)
    )
    rule_id = await cost_basis_rule(two_costs, "cb-empty", DEAR_ACCOUNT)
    await push(redis_client, Decimal("1"), datetime.now(UTC))

    result = await alerts.evaluate(two_costs, redis_client, new_traceparent())

    assert result.insufficient == 1
    states = await states_by_rule(two_costs)
    assert states[rule_id] == State.INSUFFICIENT_DATA.value


@pytest.mark.asyncio
async def test_a_position_sold_out_has_no_average_cost_either(
    two_costs: psycopg.AsyncConnection, redis_client: Redis
):
    """The sharper half, and the one deleting the rows does not reach.

    An account with no transactions has no entry in the fold at all. An account that
    bought and then sold the lot has one, with `quantity` at zero and a **real**
    `avg_cost` still on it -- 200 here. Comparing a live price against that average
    reports a drawdown about a holding that was closed, and at any price below it the
    rule fires for ever. So the zero-quantity entry is dropped where the fold is read,
    and this is the test that says so: removing the `quantity != 0` filter leaves the
    no-transactions case passing and only breaks here.
    """
    await two_costs.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, currency, source, external_id)
        VALUES (1, %s, %s, 'sell', current_date - 5, -1, 210, 'USD', 'manual', 'cb-out')
        """,
        (DEAR_ACCOUNT, INSTRUMENT_ID),
    )
    rule_id = await cost_basis_rule(two_costs, "cb-sold", DEAR_ACCOUNT)
    t0 = datetime.now(UTC)
    await push(redis_client, Decimal("1"), t0)

    result = await alerts.evaluate(two_costs, redis_client, new_traceparent(), now=t0)

    assert result.insufficient == 1
    states = await states_by_rule(two_costs)
    assert states[rule_id] == State.INSUFFICIENT_DATA.value


@pytest.mark.asyncio
async def test_a_reversed_buy_does_not_reach_the_reference_price(
    two_costs: psycopg.AsyncConnection, redis_client: Redis
):
    """Removal in pairs, at the one reader that had never exercised it.

    `reversal_pairs` drops the correcting row *and* the row it names, retroactively, so a
    mistaken purchase never contributed to the average at any date. A reference price
    that quietly included a reversed buy is wrong in a way no total would show -- both
    accounts would still sum correctly.
    """
    mistake = await buy(two_costs, DEAR_ACCOUNT, "9", "1000")
    # `_MIRROR_KIND` maps buy to sell, and `sign_out` requires the quantity be negative.
    await two_costs.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, currency, source, external_id, reverses_txn_id)
        VALUES (1, %s, %s, 'sell', current_date - 10, -9, 1000, 'USD', 'manual',
                %s, %s)
        """,
        (DEAR_ACCOUNT, INSTRUMENT_ID, f"reverse:{mistake}", mistake),
    )
    rule_id = await cost_basis_rule(two_costs, "cb-reversed", DEAR_ACCOUNT)
    # 195 against the honest average of 200 is 2.5% and stays OK. Against an average the
    # reversed pair polluted -- 910 over 10 units -- it would be 79% and fire. So the
    # assertion is a *quiet* rule, which is the direction that cannot pass by accident.
    t0 = datetime.now(UTC)
    await push(redis_client, Decimal("195"), t0)
    await alerts.evaluate(two_costs, redis_client, new_traceparent(), now=t0)
    result = await alerts.evaluate(
        two_costs, redis_client, new_traceparent(), now=t0 + timedelta(seconds=1)
    )

    assert result.evaluated == 1, "the rule was read, so the quiet below is a verdict"
    states = await states_by_rule(two_costs)
    assert rule_id not in states, "OK writes no row"


@pytest.mark.asyncio
async def test_the_ledger_is_folded_once_per_account_for_the_whole_run(
    two_costs: psycopg.AsyncConnection, redis_client: Redis
):
    """Two rules on one account is one fold, not two.

    The minute job runs every minute over every rule, and the fold is identical work for
    every rule on the same account -- the rule `domain/series.intraday_series` states one
    layer out. Counted rather than trusted: a cache keyed on the wrong thing still
    returns the right number and only costs money.
    """
    await cost_basis_rule(two_costs, "cb-one", DEAR_ACCOUNT)
    await cost_basis_rule(two_costs, "cb-two", DEAR_ACCOUNT)
    await push(redis_client, Decimal("90"), datetime.now(UTC))

    folds = 0
    original = alerts.ledger_store.txns_by_account

    async def counting(*args, **kwargs):
        nonlocal folds
        folds += 1
        return await original(*args, **kwargs)

    alerts.ledger_store.txns_by_account = counting  # type: ignore[assignment]
    try:
        await alerts.evaluate(two_costs, redis_client, new_traceparent())
    finally:
        alerts.ledger_store.txns_by_account = original  # type: ignore[assignment]

    assert folds == 1
