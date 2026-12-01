"""GET /metrics -- Prometheus text exposition format, hand-rolled.

No `prometheus_client` dependency: the format is a handful of lines and the export is a
fixed set of series, so a library would add a dependency and an in-process registry to
manage in exchange for nothing.

Everything is queried live rather than accumulated in this process. Every series is a
gauge except `fin_stream_ticks_total`, a counter: the streamer only increments it, and
it resets when that process restarts, which `rate()` handles.

What is worth alerting on, and why each one exists:

  fin_job_queue_depth{state="queued"}   growing means the consumer cannot keep up
  fin_job_queue_depth{state="dead"}     any non-zero value needs a human
  fin_job_oldest_queued_seconds         the honest latency signal; depth alone
                                        cannot distinguish a burst from a stall
  fin_default_partition_rows            non-zero means ensure_partitions has
                                        been missing runs (Block 02 section 13)
  fin_outbox_pending                    a stuck outbox means alerts are not
                                        being delivered
  fin_heartbeat_age_seconds             per role, and additionally per instance
                                        for the streamer kind, from the same
                                        Redis keys the exec probe reads
  fin_stream_last_tick_age_seconds      a connected but silent feed; the
                                        heartbeat cannot see this
  fin_stream_ticks_total                by outcome, and the outcomes are a
                                        partition. `rejected` is a distinct
                                        trade that lost the last-price race and
                                        still reached the bar; `duplicate` is a
                                        provable repeat and the only one that did
                                        not. Sustained growth in rejected means a
                                        source is delivering out of order;
                                        unknown_instrument growing means a feed
                                        is subscribed to something the ledger
                                        does not have
  fin_stream_rejected_quantity          how much those rejections carried, which
                                        the count cannot say. A rejected tick
                                        never reaches the accumulator, so this
                                        sizes `minute_bar.volume`'s
                                        understatement; the
                                        rejected_unknown_quantity label counts
                                        the ticks that carried no quantity, so
                                        the sum is not read as complete
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from app.health.heartbeat import ROLES, STREAMER, age
from app.health.stream_status import read as read_stream_status
from app.services.partitions import default_partition_rows
from app.settings import get_settings
from app.store import jobs as job_store
from app.store import outbox as outbox_store
from app.store.db import connection
from app.store.partitions import PARTITIONED_TABLES
from app.store.redis import get_client

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

# Absent metrics are not zero. When a value cannot be read -- Redis is down, a
# table does not exist yet -- the series is omitted entirely rather than
# exported as 0, because a real 0 and a failed read call for opposite
# responses. Prometheus treats a missing series as stale, which is correct.
_MISSING = None


def _text(value: int | Decimal) -> str:
    """A quantity leaves as plain decimal digits, never scientific notation.

    `normalize()` alone can produce `1E+3`, which Prometheus rejects and `Decimal`
    would read back as a different string. The two travel together, as everywhere
    else on a serialization boundary.
    """
    return str(value) if isinstance(value, int) else format(value.normalize(), "f")


COUNTERS: frozenset[str] = frozenset({"fin_stream_ticks_total"})


def _render(
    name: str, help_text: str, samples: list[tuple[dict[str, str], int | Decimal]]
) -> list[str]:
    if not samples:
        return []
    kind = "counter" if name in COUNTERS else "gauge"
    lines = [f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"]
    for labels, raw in samples:
        value = _text(raw)
        if not labels:
            lines.append(f"{name} {value}")
            continue
        rendered = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
        lines.append(f"{name}{{{rendered}}} {value}")
    return lines


async def _default_partition_rows(conn) -> list[tuple[dict[str, str], int]]:
    """A partition that does not exist is omitted, not exported as zero."""
    out: list[tuple[dict[str, str], int]] = []
    for table in sorted(PARTITIONED_TABLES):
        rows = await default_partition_rows(conn, table)
        if rows is _MISSING:
            continue
        out.append(({"table": table}, rows))
    return out


Series = list[tuple[dict[str, str], int | Decimal]]


async def _heartbeat_ages(client, instances: tuple[str, ...]) -> Series:
    """One sample per live process: the worker, plus each declared streamer.

    The worker carries no `instance` label rather than an empty one, so
    `fin_heartbeat_age_seconds{role="worker"}` keeps matching exactly what it
    matched before this became per-instance.

    The loop is in here rather than around `_render` on purpose: `_render` emits a
    `# HELP` and a `# TYPE` line for any non-empty sample list, so calling it once
    per instance would produce a second `# HELP fin_heartbeat_age_seconds` -- which
    is invalid exposition format and which nothing in this module would notice.
    """
    out: Series = []
    try:
        for role in ROLES:
            wanted: tuple[str | None, ...] = instances if role == STREAMER else (None,)
            for instance in wanted:
                elapsed = await age(client, role, instance=instance)
                if elapsed is None:
                    # No heartbeat recorded is not "zero seconds old". Omit it.
                    # At the instance level too: one silent feed beside a healthy
                    # one must not read as the whole kind being down.
                    continue
                labels = {"role": role}
                if instance is not None:
                    labels["instance"] = instance
                out.append((labels, int(elapsed.total_seconds())))
    except Exception:  # noqa: BLE001  metrics must never fail the scrape
        return []
    return out


async def _stream_series(client, instances: tuple[str, ...]) -> tuple[Series, Series, Series]:
    """(last tick age, tick counts) over every declared instance.

    Both empty when no declared instance has reported. One try around the whole
    loop rather than one per instance, because they share the connection: a Redis
    outage blanks all of them together, which is the honest answer.

    `src` is the provider that wrote the record and `instance` is the process that
    published it -- related and not equal, `finnhub_ws` against `finnhub`. Both are
    carried so the tick-age series can be joined to the heartbeat series above,
    which is the query for "the process is up and its feed is silent".
    """
    ages: Series = []
    counts: Series = []
    volumes: Series = []
    try:
        for instance in instances:
            status = await read_stream_status(client, instance)
            if status is None:
                continue
            labels = {"instance": instance, "src": status.source}
            if status.last_tick_at is not None:
                # No tick yet is not "zero seconds since the last tick". Omitted, so
                # an alert on this series cannot fire on a streamer that has never
                # received anything -- that case belongs to the probe, which knows
                # whether the source promised ticks at all.
                since = int((datetime.now(UTC) - status.last_tick_at).total_seconds())
                ages.append((labels, since))
            counts += [
                ({**labels, "outcome": "accepted"}, status.accepted),
                ({**labels, "outcome": "rejected"}, status.rejected),
                ({**labels, "outcome": "late"}, status.late),
                ({**labels, "outcome": "unknown_instrument"}, status.unknown_instrument),
                ({**labels, "outcome": "future_dated"}, status.future_dated),
            ]
            # Omitted rather than zeroed on a record that predates the split, for
            # the reason above: the outcomes are a partition, and a fabricated 0
            # would make a sum over them add up while being wrong.
            if status.duplicates is not None:
                counts.append(({**labels, "outcome": "duplicate"}, status.duplicates))
            # Omitted rather than zeroed when the writer predates the field: a
            # streamer that has rejected nothing and one that cannot say are
            # different answers, and this series exists to size a known loss.
            if status.rejected_volume is not None:
                volumes.append(({**labels, "outcome": "rejected"}, status.rejected_volume))
            if status.rejected_volume_unknown is not None:
                volumes.append(
                    ({**labels, "outcome": "rejected_unknown_quantity"},
                     status.rejected_volume_unknown)
                )
    except Exception:  # noqa: BLE001  metrics must never fail the scrape
        return [], [], []
    return ages, counts, volumes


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
            # The same statement the sender's own depth check runs, so the
            # scrape and the service can never disagree about what "pending"
            # means -- two copies of one predicate is how they drift.
            [({}, await outbox_store.pending_depth(conn))],
        )

    # Declared rather than discovered: see Settings.declared_streamers. The client
    # is resolved once and passed in, so both helpers read one connection and are
    # reachable from a test without patching module internals.
    client = get_client()
    instances = get_settings().declared_streamers

    lines += _render(
        "fin_heartbeat_age_seconds",
        "Seconds since each long-running process last wrote its heartbeat.",
        await _heartbeat_ages(client, instances),
    )

    tick_ages, tick_counts, tick_volumes = await _stream_series(client, instances)
    lines += _render(
        "fin_stream_last_tick_age_seconds",
        "Seconds since the streamer last received a tick from its source.",
        tick_ages,
    )
    lines += _render(
        "fin_stream_rejected_quantity",
        "Quantity carried by ticks the last-price guard rejected, which never "
        "reached a minute bar. `rejected_unknown_quantity` counts those that "
        "carried no quantity at all, so the sum is not read as complete.",
        tick_volumes,
    )
    lines += _render(
        "fin_stream_ticks_total",
        "Ticks seen by the streamer since it started, by outcome.",
        tick_counts,
    )

    return "\n".join(lines) + "\n"
