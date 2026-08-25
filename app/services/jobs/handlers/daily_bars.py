"""daily_bars -- yesterday's daily bar for every instrument with a bar alias.

Block 01 section 7. Idempotent by upsert, so at-least-once delivery is safe and
a re-run costs one call per instrument and changes nothing.

A named failure is logged and the job still succeeds: one provider being down
must not discard the bars that did arrive, and retrying the whole run would
re-fetch the half that worked. **That reasoning holds only while some bars did
arrive**, and for a while this file applied it unconditionally -- so a run in
which every source failed also recorded `state='done'` with an empty
`last_error`. It happened: a nightly run asked Alpaca for a window ending twelve
minutes in the past, was refused for all six equities, and one trading day went
missing with nothing in the job table saying so. `raise_if_nothing_landed` is
where that distinction now lives, and a partial failure is written onto the job
row rather than only into a log a container restart discards.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import ingest_poll
from app.services.jobs.registry import EmptyPayload, JobMeta, register
from app.store import jobs as job_store

log = get_logger(__name__)


@register("daily_bars", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    result = await ingest_poll.poll_daily_bars(conn)
    # A failure the job survives is still a failure somebody should be able to find by
    # grepping for WARNING. INFO put it in the same bucket as every healthy run, which is
    # how it went unnoticed for a day.
    emit = log.warning if result.failures else log.info
    emit(
        "daily bars polled",
        extra={
            "job_id": meta.id,
            "bars_written": result.written,
            "poll_skipped": result.skipped,
            "poll_failures": result.failures,
        },
    )
    result.raise_if_nothing_landed("daily bars")
    if result.failures:
        await job_store.note_partial_failure(
            conn, meta.id, f"partial: {result.written} bars written; {result.failures}"
        )
