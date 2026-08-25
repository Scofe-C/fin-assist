"""daily_fx -- one rate per date for every pair the instrument set needs.

Block 01 section 7. `fx_rate.rate_date` exists so a period P&L can convert at the
rate of the period; this is what fills it. Idempotent by upsert.

The outcome rules are `daily_bars`' and they are shared rather than restated:
`raise_if_nothing_landed` refuses to report success for a poll that wrote nothing
and had failures, a partial failure lands on the job row, and a source skipped for
a missing credential is neither. This handler had the identical defect and would
have been the second place to find it -- which is the argument for the decision
living on `PollResult` instead of in each handler.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import ingest_poll
from app.services.jobs.registry import EmptyPayload, JobMeta, register
from app.store import jobs as job_store

log = get_logger(__name__)


@register("daily_fx", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    result = await ingest_poll.poll_daily_fx(conn)
    emit = log.warning if result.failures else log.info
    emit(
        "daily fx polled",
        extra={
            "job_id": meta.id,
            "rates_written": result.written,
            "poll_skipped": result.skipped,
            "poll_failures": result.failures,
        },
    )
    result.raise_if_nothing_landed("daily fx")
    if result.failures:
        await job_store.note_partial_failure(
            conn, meta.id, f"partial: {result.written} rates written; {result.failures}"
        )
