"""send_outbox -- drain the transactional outbox to SMTP, every 30 seconds.

Block 01 section 7. This is the only job with an external side effect that
cannot be rolled back: once the SMTP server has accepted the message, no
transaction can take it back. Everything else about the design follows from
that one asymmetry.

The row is claimed with FOR UPDATE SKIP LOCKED and marked in the *same*
transaction as the send. A crash after the server accepted but before the commit
therefore re-sends -- at-least-once, deliberately, because the alternative
(marking sent before sending) loses mail on a crash, and losing a risk
notification is worse than repeating one. `dedup_key` keeps the duplicate from
ever being created upstream, so the only duplicate possible is this narrow
crash window rather than a routine re-evaluation.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.services import outbox
from app.services.jobs.registry import EmptyPayload, JobMeta, register


@register("send_outbox", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    await outbox.send_pending(conn)
