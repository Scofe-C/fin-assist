"""expire_stale_proposals -- release a `pref_key` a proposal has been holding.

Block 07 section 3.3. The partial unique index `WHERE status = 'proposed'` allows
one unresolved proposal per key, which is what stops a model asking the same
question twice -- and, without this job, what stops it ever asking again. A card
somebody scrolled past holds its key for good.

So an unjudged proposal becomes a rejection, and `rejected_at` starts the thirty
day cooldown, which is the difference between "we will ask again in a month" and
"we will never ask again". Section 3.3 conditions that on `seen_at`; the store
adds a second branch for a proposal nobody ever rendered, because that one is the
same lock reached through the other door.

Daily, and `trading_day` stays NULL: nothing waits on it, and this has nothing to
do with a market being open. Idempotent by construction -- a second run in the
same day finds the rows it moved yesterday are no longer `proposed`.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services.jobs.registry import EmptyPayload, JobMeta, register
from app.store import preferences as pref_store

log = get_logger(__name__)


@register("expire_stale_proposals", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    expired = await pref_store.expire_proposals(conn)
    log.info(
        "stale preference proposals expired",
        extra={
            "job_id": meta.id,
            "expired": expired,
            "seen_days": pref_store.PROPOSAL_SEEN_EXPIRY_DAYS,
            "unseen_days": pref_store.PROPOSAL_UNSEEN_EXPIRY_DAYS,
        },
    )
