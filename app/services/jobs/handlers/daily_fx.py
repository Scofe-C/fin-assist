"""daily_fx -- one rate per date for every pair the instrument set needs.

Block 01 section 7. `fx_rate.rate_date` exists so a period P&L can convert at the
rate of the period; this is what fills it. Idempotent by upsert.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import ingest_poll
from app.services.jobs.registry import EmptyPayload, JobMeta, register

log = get_logger(__name__)


@register("daily_fx", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    result = await ingest_poll.poll_daily_fx(conn)
    log.info(
        "daily fx polled",
        extra={
            "job_id": meta.id,
            "rates_written": result.written,
            "poll_skipped": result.skipped,
            "poll_failures": result.failures,
        },
    )
