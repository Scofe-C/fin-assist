"""Schema-level contracts: partition fallback, idempotency, portfolio-scoped
alert uniqueness.

Ownership comes from the Regime 1 table in the eval/CI design doc:
  idempotency (owned by Block 01)  inserting the same dedup_key twice leaves
                                   exactly one outbox row; enqueueing the same
                                   (kind, idempotency_key) twice leaves exactly
                                   one job row
  FSM exhaustion (owned by Block 02)  one test per transition edge -- that is
                                      Unit 5, not here
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest

from app.store.partitions import default_partition_name, partition_name


def _traceparent(fill: str) -> str:
    """A well-formed W3C traceparent. job/outbox declare the column NOT NULL."""
    return f"00-{fill * 32}-{fill * 16}-01"


async def _an_instrument(conn: psycopg.AsyncConnection, symbol: str) -> int:
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency)
        VALUES ('equity', 'XNAS', %s, 'USD') RETURNING id
        """,
        (symbol,),
    )
    row = await cur.fetchone()
    assert row is not None
    return row["id"]


# -- partitions ---------------------------------------------------------------

async def test_minute_bar_within_range_lands_in_month_partition(
    conn: psycopg.AsyncConnection,
) -> None:
    instrument = await _an_instrument(conn, "__PART_IN__")
    bucket = datetime.now(UTC).replace(second=0, microsecond=0)
    await conn.execute(
        """
        INSERT INTO minute_bar (instrument_id, bucket, open, high, low, close,
                                tick_count, src)
        VALUES (%s, %s, %s, %s, %s, %s, 1, 'test')
        """,
        (instrument, bucket, Decimal("1"), Decimal("2"), Decimal("1"), Decimal("2")),
    )
    cur = await conn.execute(
        "SELECT tableoid::regclass AS part FROM minute_bar WHERE instrument_id = %s",
        (instrument,),
    )
    row = await cur.fetchone()
    assert row is not None
    assert str(row["part"]) == partition_name("minute_bar", bucket.date())


async def test_out_of_range_insert_lands_in_default_partition_not_error(
    conn: psycopg.AsyncConnection,
) -> None:
    """Without a DEFAULT partition, an out-of-range insert errors outright.

    Landing in DEFAULT is not "fine", though: a non-empty DEFAULT partition
    means pre-creation failed, which is an ops alert (Unit 2's /metrics).
    """
    instrument = await _an_instrument(conn, "__PART_OUT__")
    far_future = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(days=3650)
    await conn.execute(
        """
        INSERT INTO minute_bar (instrument_id, bucket, open, high, low, close,
                                tick_count, src)
        VALUES (%s, %s, %s, %s, %s, %s, 1, 'test')
        """,
        (instrument, far_future, Decimal("1"), Decimal("2"), Decimal("1"), Decimal("2")),
    )
    cur = await conn.execute(
        "SELECT tableoid::regclass AS part FROM minute_bar WHERE instrument_id = %s",
        (instrument,),
    )
    row = await cur.fetchone()
    assert row is not None
    assert str(row["part"]) == default_partition_name("minute_bar")


async def test_daily_bar_has_deep_history_partitions(conn: psycopg.AsyncConnection) -> None:
    """GARCH needs 2-3 years of history; a backfill must not all land in DEFAULT."""
    cur = await conn.execute("""
        SELECT count(*) AS n
        FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = 'daily_bar'::regclass
    """)
    row = await cur.fetchone()
    assert row is not None
    # 36 history months + current + 3 future + DEFAULT
    assert row["n"] >= 40, f"daily_bar has only {row['n']} partitions; backfill hits DEFAULT"


# -- idempotency --------------------------------------------------------------

_ENQUEUE = """
    INSERT INTO job (kind, payload, traceparent, idempotency_key)
    VALUES (%s, '{}'::jsonb, %s, %s)
    ON CONFLICT ON CONSTRAINT job_idem_uq DO NOTHING
"""


async def test_same_kind_and_key_enqueues_exactly_one_job(
    conn: psycopg.AsyncConnection,
) -> None:
    """One evaluation per minute bucket, even across restarts, clock skew, or
    two worker replicas racing."""
    key = "2026-08-05T14:23Z"
    await conn.execute(_ENQUEUE, ("evaluate_alerts", _traceparent("a"), key))
    await conn.execute(_ENQUEUE, ("evaluate_alerts", _traceparent("a"), key))

    cur = await conn.execute(
        "SELECT count(*) AS n FROM job WHERE kind = 'evaluate_alerts' AND idempotency_key = %s",
        (key,),
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["n"] == 1


async def test_different_kinds_may_share_an_idempotency_key(
    conn: psycopg.AsyncConnection,
) -> None:
    """Two job kinds using the same bucket string must both get enqueued.

    This is the exact failure the constraint change was made for. Under the
    original global UNIQUE(idempotency_key), the second insert would hit the
    conflict, ON CONFLICT DO NOTHING would swallow it, and that job would
    silently never run -- no error, no row, nothing to grep for.

    Scoping the constraint by kind makes the collision impossible rather than
    merely discouraged by a naming convention.
    """
    shared = "2026-08-05"
    await conn.execute(_ENQUEUE, ("daily_bars", _traceparent("b"), shared))
    await conn.execute(_ENQUEUE, ("daily_fx", _traceparent("b"), shared))

    cur = await conn.execute(
        "SELECT kind FROM job WHERE idempotency_key = %s ORDER BY kind", (shared,)
    )
    kinds = [row["kind"] for row in await cur.fetchall()]
    assert kinds == ["daily_bars", "daily_fx"], (
        f"expected both kinds enqueued, got {kinds}; a cross-kind key collision is "
        "silently dropping a job"
    )


async def test_null_idempotency_keys_do_not_collide(conn: psycopg.AsyncConnection) -> None:
    """idempotency_key is nullable, and NULLs never conflict in a unique constraint.

    This is the schema property, asserted on its own. No production job uses it:
    `enrich_alert_narrative` arrived in Unit 28 and keys itself on the outbox row
    it is enriching, precisely because a NULL key would let a replayed evaluation
    queue a second job for the same paragraph.

    Counted by traceparent and not by kind. The count was on `kind` and was
    correct until that kind acquired a real producer, at which point a developer's
    running worker made this test fail on its own committed rows -- the shared-sink
    mistake Unit 27 recorded about MailHog, arriving here through a table.
    """
    trace = _traceparent("c")
    insert = """
        INSERT INTO job (kind, payload, traceparent)
        VALUES ('enrich_alert_narrative', '{}'::jsonb, %s)
    """
    await conn.execute(insert, (trace,))
    await conn.execute(insert, (trace,))

    cur = await conn.execute(
        "SELECT count(*) AS n FROM job WHERE kind = 'enrich_alert_narrative' "
        "AND traceparent = %s",
        (trace,),
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["n"] == 2


async def test_job_carries_trading_day_and_last_error(conn: psycopg.AsyncConnection) -> None:
    """trading_day and last_error exist and are nullable.

    trading_day is the exchange trading day the job's *work* belongs to, not
    created_at::date -- Unit 2's daily dependency chain looks jobs up by
    (kind, trading_day, state).
    """
    await conn.execute(
        """
        INSERT INTO job (kind, payload, traceparent, trading_day, last_error)
        VALUES ('daily_risk_model', '{}'::jsonb, %s, DATE '2026-08-05', 'boom')
        """,
        (_traceparent("d"),),
    )
    cur = await conn.execute("""
        SELECT 1 AS ok FROM job
        WHERE kind = 'daily_risk_model' AND trading_day = DATE '2026-08-05'
          AND last_error = 'boom'
    """)
    assert await cur.fetchone() is not None

    # Both nullable: a job not tied to a trading day, and one that has not failed.
    await conn.execute(
        "INSERT INTO job (kind, payload, traceparent) VALUES ('send_outbox', '{}'::jsonb, %s)",
        (_traceparent("e"),),
    )
    cur = await conn.execute(
        "SELECT trading_day, last_error FROM job WHERE kind = 'send_outbox'"
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["trading_day"] is None
    assert row["last_error"] is None


async def test_same_dedup_key_writes_exactly_one_outbox_row(
    conn: psycopg.AsyncConnection,
) -> None:
    """dedup_key UNIQUE is the entire email-idempotency mechanism -- a repeated
    insert hits the constraint and becomes a no-op."""
    dedup = "e" * 64
    insert = """
        INSERT INTO outbox (dedup_key, channel, payload, traceparent)
        VALUES (%s, 'email', '{"rendered": "..."}'::jsonb, %s)
        ON CONFLICT (dedup_key) DO NOTHING
    """

    await conn.execute(insert, (dedup, _traceparent("f")))
    await conn.execute(insert, (dedup, _traceparent("f")))

    cur = await conn.execute("SELECT count(*) AS n FROM outbox WHERE dedup_key = %s", (dedup,))
    row = await cur.fetchone()
    assert row is not None
    assert row["n"] == 1


# -- portfolio-scoped alerts --------------------------------------------------

async def test_portfolio_scoped_alert_state_is_unique_per_rule(
    conn: psycopg.AsyncConnection,
) -> None:
    """The constraint already guarantees this; the test guards against someone
    later changing UNIQUE NULLS NOT DISTINCT into a plain UNIQUE.

    Under a plain UNIQUE, two rows with instrument_id IS NULL could coexist and
    a portfolio-level alert would fire twice.
    """
    cur = await conn.execute("""
        INSERT INTO alert_rule (user_id, rule_key, version, spec)
        VALUES (1, '__test_portfolio__', 1, '{"type":"metric_threshold"}'::jsonb)
        RETURNING id
    """)
    rule = await cur.fetchone()
    assert rule is not None

    insert = """
        INSERT INTO alert_state (alert_rule_id, instrument_id, state, trading_day)
        VALUES (%s, NULL, 'OK', DATE '2026-08-05')
    """
    await conn.execute(insert, (rule["id"],))
    with pytest.raises(psycopg.errors.UniqueViolation):
        await conn.execute(insert, (rule["id"],))
    await conn.rollback()
