"""The alert path against real Postgres and real Redis.

Unit tests cover the state machine; this file covers everything the machine is
not allowed to know. What is actually being checked is that four pieces written
separately agree: the seeded rule in migration 016, the SQL in `store/alerts.py`,
the last price the streamer writes to Redis, and the transaction boundary that
makes an `alert_event` and its `outbox` row commit together.

Every test rolls back, so the seeded rule is read but never modified.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.domain.alert_engine import State
from app.domain.ticks import Tick
from app.services import alerts
from app.store import lastprice
from app.tracing import new_traceparent

# migration 016 seeds instrument 2 with this as its previous close.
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
    """
    for table in ("outbox", "alert_event", "alert_state"):
        await conn.execute(f"DELETE FROM {table}")  # noqa: S608  fixed names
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
    assert [(t.rule_key, t.instrument_id) for t in targets] == [
        ("btc-drawdown-dev", INSTRUMENT_ID)
    ]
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
    fail, and a risk notification must never depend on it."""
    trace = new_traceparent()
    t0 = datetime.now(UTC)
    await push(redis_client, BREACHED, t0)
    await alerts.evaluate(conn, redis_client, trace, now=t0)
    t1 = t0 + timedelta(seconds=60)
    await push(redis_client, BREACHED, t1)
    await alerts.evaluate(conn, redis_client, trace, now=t1)

    payload = (await outbox_rows(conn))[0]["payload"]
    assert payload["narrative_status"] == "skipped"
    assert "BTCUSDT" in payload["subject"]
    assert "BTCUSDT" in payload["rendered"]
    assert "57575.09" in payload["rendered"]
    assert payload["to"]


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
