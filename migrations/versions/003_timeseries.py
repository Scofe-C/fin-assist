"""003_timeseries — daily_bar · minute_bar（含分区）· fx_rate。

docs/blocks/02-database.md §3、§13。

adjust_kind 进主键 → raw（估值）与 back（收益率/技术指标/GARCH）物理隔离。
minute_bar.high 是告警 sustain 判定读的字段（01-infra-scheduling.md §3）：
只读 last_price 会看不到分钟内的回升，"持续"的真实含义是窗口内最高价仍低于阈值。

分区区间的选择（本会话决定，文档只说了"按月，预建未来 3 个月"）：
  daily_bar   往回 36 个月 —— GARCH 需要 2–3 年历史，回填不该全掉进 DEFAULT
  minute_bar  往回 1 个月  —— 保留期只有 90 天
两者都往前 3 个月，之后由每月的 ensure_partitions job 接手（Unit 2）。

DEFAULT 分区是兜底：没有它，超出预建范围的插入会直接报错。
DEFAULT 分区行数 > 0 即说明预建失败，是一条运维告警（Unit 2 的 /metrics）。

Revision ID: 003_timeseries
Revises: 002_ledger
"""

from __future__ import annotations

from datetime import UTC, datetime

from alembic import op

from app.store.partitions import (
    add_months,
    create_default_partition_sql,
    create_partition_sql,
    default_partition_name,
    months_between,
    partition_name,
)

revision = "003_timeseries"
down_revision = "002_ledger"
branch_labels = None
depends_on = None

DAILY_BACK_MONTHS = 36
MINUTE_BACK_MONTHS = 1
FORWARD_MONTHS = 3


def _span(back_months: int) -> tuple:
    today = datetime.now(UTC).date()
    return add_months(today, -back_months), add_months(today, FORWARD_MONTHS + 1)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE daily_bar (
          instrument_id int  NOT NULL REFERENCES instrument(id),
          bar_date      date NOT NULL,
          adjust_kind   text NOT NULL CHECK (adjust_kind IN ('raw','back')),
          open px, high px, low px, close px NOT NULL,
          volume        qty,
          src           text NOT NULL,
          as_of         timestamptz NOT NULL,
          PRIMARY KEY (instrument_id, bar_date, adjust_kind)
        ) PARTITION BY RANGE (bar_date)
    """)

    op.execute("""
        CREATE TABLE minute_bar (
          instrument_id int NOT NULL REFERENCES instrument(id),
          bucket        timestamptz NOT NULL,
          open px, high px, low px, close px NOT NULL,
          volume        qty,
          tick_count    int NOT NULL,
          src           text NOT NULL,
          PRIMARY KEY (instrument_id, bucket)
        ) PARTITION BY RANGE (bucket)
    """)

    for table, back in (("daily_bar", DAILY_BACK_MONTHS), ("minute_bar", MINUTE_BACK_MONTHS)):
        start, end = _span(back)
        for month in months_between(start, end):
            op.execute(create_partition_sql(table, month))
        op.execute(create_default_partition_sql(table))

    op.execute("CREATE INDEX ON daily_bar  (instrument_id, bar_date DESC)")
    op.execute("CREATE INDEX ON minute_bar (instrument_id, bucket DESC)")

    # fx_rate 存 as_of + src，让报告里的历史换算可复现
    op.execute("""
        CREATE TABLE fx_rate (
          base  currency_code NOT NULL,
          quote currency_code NOT NULL,
          rate_date date NOT NULL,
          rate  ratio NOT NULL,
          src   text NOT NULL,
          as_of timestamptz NOT NULL,
          PRIMARY KEY (base, quote, rate_date)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fx_rate CASCADE")
    for table, back in (("daily_bar", DAILY_BACK_MONTHS), ("minute_bar", MINUTE_BACK_MONTHS)):
        start, end = _span(back)
        for month in months_between(start, end):
            op.execute(f"DROP TABLE IF EXISTS {partition_name(table, month)} CASCADE")
        op.execute(f"DROP TABLE IF EXISTS {default_partition_name(table)} CASCADE")
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
