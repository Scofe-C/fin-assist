"""Partition maintenance: create the months a write needs, and report DEFAULT.

The SQL builders are pure and live in `store/partitions.py`. This module is the
I/O half, and it exists because three callers had started to grow their own copy
of "does this partition exist" and "how many rows are stranded in DEFAULT": the
monthly job, /metrics, and now the backfill. One concept with two implementations
is the shape this codebase has been bitten by four times.

**Why a non-empty DEFAULT partition is not merely an ops warning.** Postgres
refuses `CREATE TABLE ... PARTITION OF ... FOR VALUES FROM (a) TO (b)` while
DEFAULT holds a row inside `[a, b)`, because it has to revalidate DEFAULT's
implicit constraint. So rows that fell through do not just raise a gauge -- they
make the real partition uncreatable, and a metrics blip becomes a schema repair.
Attaching also takes ACCESS EXCLUSIVE on the parent and scans DEFAULT, held to
commit, which blocks every reader including the minute alert evaluation.

Two rules follow, and both are the caller's to keep:

  - call `ensure_months` in its own transaction and commit it *before* inserting
  - ask `uncovered_months` first and refuse rather than letting a row fall through
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from psycopg import AsyncConnection

from app.store.partitions import (
    create_partition_sql,
    default_partition_name,
    month_start,
    months_between,
    next_month,
    partition_name,
)


async def relation_exists(conn: AsyncConnection, name: str) -> bool:
    cur = await conn.execute("SELECT to_regclass(%s) AS oid", (name,))
    row = await cur.fetchone()
    return bool(row and row["oid"] is not None)


async def default_partition_rows(conn: AsyncConnection, table: str) -> int | None:
    """Rows stranded in `table`'s DEFAULT partition, or None if it does not exist.

    None rather than 0, because a partition that is absent and one that is empty
    call for opposite responses -- /metrics omits the series entirely for the
    first, which is the missing-is-not-zero rule applied to a gauge.
    """
    partition = default_partition_name(table)
    if not await relation_exists(conn, partition):
        return None
    cur = await conn.execute(f"SELECT count(*) AS n FROM {partition}")  # noqa: S608  fixed name
    row = await cur.fetchone()
    return row["n"] if row else 0


async def ensure_months(
    conn: AsyncConnection, table: str, start: date, end: date
) -> list[str]:
    """Create every monthly partition covering [start, end]. Returns the new ones.

    `CREATE TABLE IF NOT EXISTS`, so re-running is free; the return value is the
    only interesting signal. Run this in a transaction that commits before any
    insert -- see the module docstring.
    """
    created: list[str] = []
    for month in months_between(month_start(start), next_month(month_start(end))):
        name = partition_name(table, month)
        existed = await relation_exists(conn, name)
        await conn.execute(create_partition_sql(table, month))
        if not existed:
            created.append(name)
    return created


async def uncovered_months(
    conn: AsyncConnection, table: str, days: Iterable[date]
) -> list[date]:
    """Which of `days`' months have no real partition, sorted, deduplicated.

    A writer asks this and refuses. Letting the row land in DEFAULT instead is
    not a soft failure: it silently makes that month's partition uncreatable
    later, so the cheap moment to notice is now.
    """
    wanted = sorted({month_start(day) for day in days})
    missing = []
    for month in wanted:
        if not await relation_exists(conn, partition_name(table, month)):
            missing.append(month)
    return missing
