"""按月 RANGE 分区的 SQL 构造。

docs/blocks/02-database.md §13：
    结论：plain Postgres，按月 RANGE 分区，不引入 TimescaleDB。
    daily_bar / minute_bar 各带一个 DEFAULT 分区兜底（否则超范围插入直接报错）
    一个每月的 ensure_partitions job 预建未来 3 个月，约 30 行。
    不引入 pg_partman——一个依赖换 30 行代码不值得
    运维告警：DEFAULT 分区行数 > 0 说明预建失败

这个模块被两处用：003_timeseries migration 建初始分区，以及 Unit 2 的
ensure_partitions job。抽出来是因为两处必须生成**完全一样**的分区名和边界——
名字对不上会导致 job 反复尝试创建已存在的分区。

纯函数，不做任何 I/O。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

# 分区键的类型决定边界字面量怎么写
KEY_DATE = "date"
KEY_TIMESTAMPTZ = "timestamptz"

PARTITIONED_TABLES = {
    "daily_bar": KEY_DATE,
    "minute_bar": KEY_TIMESTAMPTZ,
}


def month_start(d: date) -> date:
    return d.replace(day=1)


def next_month(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def add_months(d: date, months: int) -> date:
    total = d.year * 12 + (d.month - 1) + months
    return date(total // 12, total % 12 + 1, 1)


def months_between(start: date, end: date) -> Iterator[date]:
    """左闭右开，逐月产出月初。"""
    cur = month_start(start)
    stop = month_start(end)
    while cur < stop:
        yield cur
        cur = next_month(cur)


def partition_name(table: str, month: date) -> str:
    return f"{table}_{month.year:04d}m{month.month:02d}"


def default_partition_name(table: str) -> str:
    return f"{table}_default"


def _bound(d: date, key_kind: str) -> str:
    if key_kind == KEY_TIMESTAMPTZ:
        return f"'{d.isoformat()} 00:00:00+00'"
    return f"'{d.isoformat()}'"


def create_partition_sql(table: str, month: date) -> str:
    key_kind = PARTITIONED_TABLES[table]
    lo, hi = month_start(month), next_month(month_start(month))
    return (
        f"CREATE TABLE IF NOT EXISTS {partition_name(table, month)} "
        f"PARTITION OF {table} "
        f"FOR VALUES FROM ({_bound(lo, key_kind)}) TO ({_bound(hi, key_kind)})"
    )


def create_default_partition_sql(table: str) -> str:
    return (
        f"CREATE TABLE IF NOT EXISTS {default_partition_name(table)} "
        f"PARTITION OF {table} DEFAULT"
    )


def drop_partition_sql(table: str, month: date) -> str:
    return f"DROP TABLE IF EXISTS {partition_name(table, month)}"
