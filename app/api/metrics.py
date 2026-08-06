"""GET /metrics -- Prometheus text exposition format, hand-rolled.

No prometheus_client dependency. The format is a handful of lines of text and
we export a fixed set of gauges; a library would add a dependency and an
in-process registry to manage in exchange for nothing here.

Everything exported is queried live rather than accumulated in memory. These
are all gauges over database state, so there is no counter to lose across a
restart, and a scrape reflects reality rather than what this process happened
to observe.

What is worth alerting on, and why each one exists:

  fin_job_queue_depth{state="queued"}   growing means the consumer cannot keep up
  fin_job_queue_depth{state="dead"}     any non-zero value needs a human
  fin_job_oldest_queued_seconds         the honest latency signal; depth alone
                                        cannot distinguish a burst from a stall
  fin_default_partition_rows            non-zero means ensure_partitions has
                                        been missing runs (Block 02 section 13)
  fin_outbox_pending                    a stuck outbox means alerts are not
                                        being delivered
  fin_heartbeat_age_seconds             per role, from the same Redis key the
                                        exec probe reads
"""

from __future__ import annotations

from app.health.heartbeat import ROLES, age
from app.store import jobs as job_store
from app.store.db import connection
from app.store.partitions import PARTITIONED_TABLES, default_partition_name

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

# Absent metrics are not zero. When a value cannot be read -- Redis is down, a
# table does not exist yet -- the series is omitted entirely rather than
# exported as 0, because a real 0 and a failed read call for opposite
# responses. Prometheus treats a missing series as stale, which is correct.
_MISSING = None


def _render(name: str, help_text: str, samples: list[tuple[dict[str, str], int]]) -> list[str]:
    if not samples:
        return []
    lines = [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
    for labels, value in samples:
        if not labels:
            lines.append(f"{name} {value}")
            continue
        rendered = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
        lines.append(f"{name}{{{rendered}}} {value}")
    return lines


async def _default_partition_rows(conn) -> list[tuple[dict[str, str], int]]:
    out: list[tuple[dict[str, str], int]] = []
    for table in sorted(PARTITIONED_TABLES):
        partition = default_partition_name(table)
        cur = await conn.execute("SELECT to_regclass(%s) AS oid", (partition,))
        row = await cur.fetchone()
        if not row or row["oid"] is None:
            continue
        cur = await conn.execute(f"SELECT count(*) AS n FROM {partition}")  # noqa: S608
        count = await cur.fetchone()
        out.append(({"table": table}, count["n"] if count else 0))
    return out


async def _outbox_pending(conn) -> int:
    cur = await conn.execute("SELECT count(*) AS n FROM outbox WHERE state='pending'")
    row = await cur.fetchone()
    return row["n"] if row else 0


async def _heartbeat_ages() -> list[tuple[dict[str, str], int]]:
    from app.store.redis import get_client

    out: list[tuple[dict[str, str], int]] = []
    try:
        client = get_client()
        for role in ROLES:
            elapsed = await age(client, role)
            if elapsed is None:
                # No heartbeat recorded is not "zero seconds old". Omit it.
                continue
            out.append(({"role": role}, int(elapsed.total_seconds())))
    except Exception:  # noqa: BLE001  metrics must never fail the scrape
        return []
    return out


async def render() -> str:
    lines: list[str] = []

    async with connection() as conn:
        depth = await job_store.queue_depth(conn)
        lines += _render(
            "fin_job_queue_depth",
            "Number of job rows per state.",
            [({"state": state}, n) for state, n in sorted(depth.items())],
        )

        oldest = await job_store.oldest_queued_age_seconds(conn)
        if oldest is not _MISSING:
            lines += _render(
                "fin_job_oldest_queued_seconds",
                "Age of the oldest job that is due but not yet claimed.",
                [({}, oldest)],
            )

        lines += _render(
            "fin_default_partition_rows",
            "Rows stranded in a DEFAULT partition; non-zero means partition "
            "pre-creation was missed.",
            await _default_partition_rows(conn),
        )

        lines += _render(
            "fin_outbox_pending",
            "Outbox rows awaiting delivery.",
            [({}, await _outbox_pending(conn))],
        )

    lines += _render(
        "fin_heartbeat_age_seconds",
        "Seconds since each long-running process last wrote its heartbeat.",
        await _heartbeat_ages(),
    )

    return "\n".join(lines) + "\n"
