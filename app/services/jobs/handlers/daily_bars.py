"""daily_bars -- yesterday's daily bar for every instrument with a bar alias.

Block 01 section 7. Idempotent by upsert, so at-least-once delivery is safe and
a re-run costs one call per instrument and changes nothing.

A named failure is logged and the job still succeeds: one provider being down
must not discard the bars that did arrive, and retrying the whole run would
re-fetch the half that worked.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import ingest_poll
from app.services.jobs.registry import EmptyPayload, JobMeta, register

log = get_logger(__name__)


@register("daily_bars", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    result = await ingest_poll.poll_daily_bars(conn)
    log.info(
        "daily bars polled",
        extra={
            "job_id": meta.id,
            "bars_written": result.written,
            "poll_skipped": result.skipped,
            "poll_failures": result.failures,
        },
    )
