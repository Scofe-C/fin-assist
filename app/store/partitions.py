"""SQL builders for monthly RANGE partitions.

Block 02 section 13:
    Plain Postgres, monthly RANGE partitions, no TimescaleDB.
    daily_bar and minute_bar each get a DEFAULT partition as a backstop
    (without one, an out-of-range insert errors outright).
    A monthly ensure_partitions job pre-creates three months ahead, about 30
    lines. No pg_partman -- one dependency is not worth 30 lines of code.
    Ops alert: a DEFAULT partition with rows in it means pre-creation failed.

Two callers use this: the 003_timeseries migration builds the initial
partitions, and Unit 2's ensure_partitions job maintains them. It is factored
out because both must produce byte-identical partition names and bounds -- a
mismatch would have the job repeatedly trying to create partitions that
already exist.

Pure functions, no I/O.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

# The partition key type decides how the bound literals are written.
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
    """Yield the first of each month, half-open [start, end)."""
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
