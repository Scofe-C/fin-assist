"""ensure_partitions -- pre-create monthly partitions for the timeseries tables.

Block 02 section 13:
    A monthly ensure_partitions job pre-creates three months ahead, about 30
    lines. No pg_partman -- one dependency is not worth 30 lines of code.
    Ops alert: a DEFAULT partition with rows in it means pre-creation failed.

The DDL is built by app.store.partitions, the same module the 003_timeseries
migration uses. That sharing is the point: both have to produce byte-identical
partition names and bounds, and if they drifted this job would keep trying to
create partitions that already exist under a different name -- succeeding
silently while the real range stayed uncovered.
"""

from __future__ import annotations

from datetime import UTC, datetime

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services.jobs.registry import EmptyPayload, JobMeta, register
from app.store.partitions import (
    PARTITIONED_TABLES,
    add_months,
    create_partition_sql,
    default_partition_name,
    month_start,
    months_between,
    partition_name,
)

log = get_logger(__name__)

# How far ahead to pre-create. Three months plus the current one, so a job that
# fails for a whole quarter still has not caused an outage -- it only shows up
# as rows accumulating in DEFAULT.
FORWARD_MONTHS = 3


@register("ensure_partitions", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    today = datetime.now(UTC).date()
    horizon = add_months(today, FORWARD_MONTHS + 1)
    created: list[str] = []

    for table in sorted(PARTITIONED_TABLES):
        for month in months_between(month_start(today), horizon):
            name = partition_name(table, month)
            # CREATE TABLE IF NOT EXISTS, so re-running is free; the interesting
            # signal is which ones did not exist yet.
            existed = await _partition_exists(conn, name)
            await conn.execute(create_partition_sql(table, month))
            if not existed:
                created.append(name)

    stranded = {
        table: await _row_count(conn, default_partition_name(table))
        for table in sorted(PARTITIONED_TABLES)
    }

    # Not "created": that is a LogRecord attribute, and the adapter would have
    # to rename it. The adapter is the safety net, not the naming convention.
    log.info(
        "partitions ensured",
        extra={
            "job_id": meta.id,
            "created_partitions": created,
            "default_partition_rows": stranded,
        },
    )

    # Rows in a DEFAULT partition mean an earlier run of this job did not
    # happen. Log it loudly; /metrics exports the same numbers so it can be
    # alerted on rather than only noticed in a log.
    for table, rows in stranded.items():
        if rows:
            log.warning(
                "default partition is not empty -- pre-creation was missed",
                extra={"table": table, "rows": rows},
            )


async def _partition_exists(conn: AsyncConnection, name: str) -> bool:
    cur = await conn.execute("SELECT to_regclass(%s) AS oid", (name,))
    row = await cur.fetchone()
    return bool(row and row["oid"] is not None)


async def _row_count(conn: AsyncConnection, table: str) -> int:
    cur = await conn.execute(f"SELECT count(*) AS n FROM {table}")  # noqa: S608  fixed names
    row = await cur.fetchone()
    return row["n"] if row else 0
