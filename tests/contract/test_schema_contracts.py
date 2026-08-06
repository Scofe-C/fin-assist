"""schema 层的契约：分区兜底、幂等、组合级告警的唯一性。

分工来自 docs/blocks/08-eval-cicd-release.md:24-37 的 Regime 1 表：
  幂等（归属 01）  同 dedup_key insert 两次 → outbox 恰好 1 行
                   同 idempotency_key 入队两次 → job 恰好 1 行
  状态机穷举（归属 02）  FSM 每一条边一个测试 —— 那是 Unit 5，不在这里
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest

from app.store.partitions import default_partition_name, partition_name


def _traceparent(fill: str) -> str:
    """一个格式合法的 W3C traceparent。job/outbox 的 traceparent 列是 NOT NULL。"""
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


# ── 分区 ────────────────────────────────────────────────────────────────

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
    """没有 DEFAULT 分区，超范围插入会直接报错（02-database.md:762）。

    兜底成功 ≠ 一切正常：DEFAULT 分区行数 > 0 说明预建失败，
    是一条运维告警（Unit 2 的 /metrics）。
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
    """GARCH 需要 2–3 年历史，回填不该全掉进 DEFAULT。"""
    cur = await conn.execute("""
        SELECT count(*) AS n
        FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = 'daily_bar'::regclass
    """)
    row = await cur.fetchone()
    assert row is not None
    # 36 个历史月 + 当月 + 3 个未来月 + DEFAULT
    assert row["n"] >= 40, f"daily_bar 只有 {row['n']} 个分区，历史回填会掉进 DEFAULT"


# ── 幂等 ────────────────────────────────────────────────────────────────

async def test_same_idempotency_key_enqueues_exactly_one_job(
    conn: psycopg.AsyncConnection,
) -> None:
    """同一分钟只评估一次：进程重启、时钟回拨、两个 worker 副本同时存在都不重复。"""
    key = "evaluate_alerts:2026-08-05T14:23Z"
    insert = """
        INSERT INTO job (kind, payload, traceparent, idempotency_key)
        VALUES ('evaluate_alerts', '{}'::jsonb, %s, %s)
        ON CONFLICT (idempotency_key) DO NOTHING
    """

    await conn.execute(insert, (_traceparent("a"), key))
    await conn.execute(insert, (_traceparent("a"), key))

    cur = await conn.execute("SELECT count(*) AS n FROM job WHERE idempotency_key = %s", (key,))
    row = await cur.fetchone()
    assert row is not None
    assert row["n"] == 1


async def test_null_idempotency_keys_do_not_collide(conn: psycopg.AsyncConnection) -> None:
    """idempotency_key 可空，且 PG 的 NULL 在唯一约束里互不冲突。

    没有天然幂等性的 job（如事件驱动的 enrich_alert_narrative）靠这个入队。
    """
    insert = """
        INSERT INTO job (kind, payload, traceparent)
        VALUES ('enrich_alert_narrative', '{}'::jsonb, %s)
    """
    await conn.execute(insert, (_traceparent("c"),))
    await conn.execute(insert, (_traceparent("c"),))

    cur = await conn.execute(
        "SELECT count(*) AS n FROM job WHERE kind = 'enrich_alert_narrative'"
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["n"] == 2


async def test_same_dedup_key_writes_exactly_one_outbox_row(
    conn: psycopg.AsyncConnection,
) -> None:
    """dedup_key UNIQUE 是邮件幂等的全部实现——重复 insert 撞唯一约束即 no-op。"""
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


# ── 组合级告警 ──────────────────────────────────────────────────────────

async def test_portfolio_scoped_alert_state_is_unique_per_rule(
    conn: psycopg.AsyncConnection,
) -> None:
    """02-database.md:292 的配套契约测试。

    约束本身已经保证了这条，测试保护的是"将来有人把 UNIQUE NULLS NOT DISTINCT
    误改成普通 UNIQUE"——那样两条 instrument_id IS NULL 的行就能共存，
    组合级告警会重复触发。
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
