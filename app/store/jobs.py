"""Job queue SQL. No business logic lives here -- only statements.

Postgres is the queue rather than Celery because the outbox has to share its
transaction: a single user has no need for horizontal scaling, and co-locating the
queue with the outbox erases the "the task ran but the email was never queued"
window by construction rather than by testing (Block 01 section 2).

Delivery is at-least-once with idempotent handlers, not exactly-once:

    tx 1   dequeue, commit -- the row is 'running' with locked_by set; the commit
           releases the row lock, so ownership is the columns and nothing else
    tx 2   handler does its work AND marks the job done, atomically

A crash between the two leaves a 'running' row that the reaper returns to
'queued', and the job runs again. That is why handler side effects must be
idempotent (outbox.dedup_key is what makes the email case safe). Trying to make
delivery exactly-once instead would require distributed consensus for no gain.

Every write that ends a run is fenced on `locked_by` and `state`: dependencies.md,
"A write that ends a job run".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

# How long a lease lives without renewal; the runner renews it every STALE_LOCK / 5.
STALE_LOCK = timedelta(minutes=5)

TERMINAL_STATES = ("done", "dead")


@dataclass(frozen=True, slots=True)
class Job:
    id: int
    kind: str
    payload: dict[str, Any]
    traceparent: str
    idempotency_key: str | None
    trading_day: date | None
    attempts: int
    max_attempts: int


def _job_from_row(row: dict[str, Any]) -> Job:
    return Job(
        id=row["id"],
        kind=row["kind"],
        payload=row["payload"],
        traceparent=row["traceparent"],
        idempotency_key=row["idempotency_key"],
        trading_day=row["trading_day"],
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
    )


async def enqueue(
    conn: AsyncConnection,
    kind: str,
    payload: dict[str, Any],
    traceparent: str,
    *,
    idempotency_key: str | None = None,
    trading_day: date | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 5,
) -> int | None:
    """Insert a job. Returns its id, or None when an identical one already exists.

    Deduplication is UNIQUE (kind, idempotency_key). Scoping by kind is what
    makes the key namespace per-kind, so two kinds can safely use the same
    bucket string -- under a global unique key the second would have been
    swallowed by DO NOTHING and simply never run.

    A None key never conflicts (Postgres NULLs are distinct in a unique
    constraint), which is how event-driven jobs with no natural idempotency
    enqueue at all.
    """
    cur = await conn.execute(
        """
        INSERT INTO job (kind, payload, traceparent, idempotency_key,
                         trading_day, run_after, max_attempts)
        VALUES (%s, %s, %s, %s, %s, COALESCE(%s, now()), %s)
        ON CONFLICT ON CONSTRAINT job_idem_uq DO NOTHING
        RETURNING id
        """,
        (kind, Jsonb(payload), traceparent, idempotency_key,
         trading_day, run_after, max_attempts),
    )
    row = await cur.fetchone()
    return row["id"] if row else None


async def dequeue(conn: AsyncConnection, worker_id: str) -> Job | None:
    """Claim one due job. This statement is the entire dequeue implementation.

    FOR UPDATE SKIP LOCKED lets concurrent workers claim different rows without
    blocking each other; without SKIP LOCKED they would serialise on the same
    head-of-queue row.
    """
    cur = await conn.execute(
        """
        UPDATE job SET state='running', locked_by=%s, locked_at=now(),
                       attempts=attempts+1
        WHERE id = (SELECT id FROM job WHERE state='queued' AND run_after<=now()
                    ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1)
        RETURNING *
        """,
        (worker_id,),
    )
    row = await cur.fetchone()
    return _job_from_row(row) if row else None


async def mark_done(conn: AsyncConnection, job_id: int, worker: str) -> bool:
    """Mark a claimed job done. False means this worker no longer owns it, and the
    caller must roll back."""
    cur = await conn.execute(
        "UPDATE job SET state='done', locked_by=NULL, locked_at=NULL "
        "WHERE id=%s AND locked_by=%s AND state='running'",
        (job_id, worker),
    )
    return cur.rowcount == 1


async def renew_lease(conn: AsyncConnection, job_id: int, worker: str) -> bool:
    """Push locked_at forward for a job this worker still runs. False means it lost it."""
    cur = await conn.execute(
        "UPDATE job SET locked_at=now() WHERE id=%s AND locked_by=%s AND state='running'",
        (job_id, worker),
    )
    return cur.rowcount == 1


async def note_partial_failure(conn: AsyncConnection, job_id: int, note: str) -> None:
    """Record something that went wrong inside a job that still succeeded.

    Called by the handler, not by the runner, and that is deliberate: the runner sees
    one bit -- the handler raised or it did not -- and a partly-successful poll is not
    expressible in one bit. The handler holds the same connection and the same
    transaction the runner commits with `mark_done`, so this lands or nothing does.

    It reuses `last_error` rather than adding a column. The column means "what went
    wrong last", which is exactly what this is; and a `done` row carrying a note is
    strictly more honest than the alternative on record, which was a `done` row with an
    empty `last_error` over a poll that had fetched nothing. Nothing reads this column to
    decide health -- it is diagnostics, and the reason it is in the table rather than only
    in a log line is that a container restart takes the log with it.
    """
    await conn.execute("UPDATE job SET last_error=%s WHERE id=%s", (note, job_id))


async def mark_failed(
    conn: AsyncConnection,
    job_id: int,
    error: str,
    *,
    worker: str,
    retry_at: datetime | None,
) -> str | None:
    """Record a failure. Returns the resulting state, or None when this worker no
    longer owns the job -- in which case nothing was written.

    retry_at=None means do not retry -- the job goes straight to 'dead'. That is
    for permanent failures such as a payload that no longer validates: retrying
    a shape mismatch just burns attempts and delays the alert that something is
    structurally wrong.

    Otherwise the job returns to 'queued' unless it has exhausted max_attempts.
    """
    cur = await conn.execute(
        """
        UPDATE job
        SET state = CASE
                WHEN %(permanent)s OR attempts >= max_attempts THEN 'dead'
                ELSE 'queued'
            END,
            run_after = COALESCE(%(retry_at)s, run_after),
            last_error = %(error)s,
            locked_by = NULL,
            locked_at = NULL
        WHERE id = %(id)s AND locked_by = %(worker)s AND state = 'running'
        RETURNING state
        """,
        {"permanent": retry_at is None, "retry_at": retry_at, "error": error,
         "id": job_id, "worker": worker},
    )
    row = await cur.fetchone()
    return row["state"] if row else None


REAPED_ERROR = "lease expired: the worker died or outran STALE_LOCK"


@dataclass(frozen=True, slots=True)
class Reaped:
    requeued: int
    dead: int


async def reap_stale(conn: AsyncConnection, older_than: timedelta = STALE_LOCK) -> Reaped:
    """Take back jobs whose lease expired: requeue them, or bury them once
    max_attempts is spent. Crash recovery, entire.

    attempts is not incremented here: the attempt was already counted at
    dequeue, and counting it twice would burn through max_attempts on a single
    crash loop.
    """
    cur = await conn.execute(
        """
        UPDATE job
        SET state = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END,
            last_error = %s,
            locked_by = NULL,
            locked_at = NULL
        WHERE state='running' AND locked_at < now() - %s
        RETURNING state
        """,
        (REAPED_ERROR, older_than),
    )
    states = [row["state"] for row in await cur.fetchall()]
    return Reaped(requeued=states.count("queued"), dead=states.count("dead"))


async def queue_depth(conn: AsyncConnection) -> dict[str, int]:
    """Row count per state. Every state is present, zero-filled.

    'failed' is reserved: the CHECK admits it and no code writes it, so it reads 0.

    Zero-filling matters for /metrics: a series that disappears when the count
    reaches zero is indistinguishable from a series that was never exported,
    and alerting rules cannot tell those apart.
    """
    cur = await conn.execute("SELECT state, count(*) AS n FROM job GROUP BY state")
    counts = {row["state"]: row["n"] for row in await cur.fetchall()}
    states = ("queued", "running", "done", "failed", "dead")
    return {state: counts.get(state, 0) for state in states}


async def oldest_queued_age_seconds(conn: AsyncConnection) -> int | None:
    """Age of the oldest due job, or None when nothing is due.

    None is not 0: "nothing waiting" and "something has been waiting zero
    seconds" are different observations, and only the first is uninteresting.
    """
    cur = await conn.execute(
        """
        SELECT EXTRACT(EPOCH FROM now() - min(run_after))::bigint AS age
        FROM job WHERE state='queued' AND run_after <= now()
        """
    )
    row = await cur.fetchone()
    return row["age"] if row and row["age"] is not None else None


async def is_kind_done(conn: AsyncConnection, kind: str, trading_day: date) -> bool:
    """Has this job kind completed for this trading day?

    The prerequisite check for the daily chain (Block 01 section 7). Dependencies
    are run_after plus this lookup -- deliberately not a DAG engine. A caller
    whose prerequisite is not met re-enqueues itself 15 minutes later, at most
    four times, then goes dead and alerts.
    """
    cur = await conn.execute(
        "SELECT 1 FROM job WHERE kind=%s AND trading_day=%s AND state='done' LIMIT 1",
        (kind, trading_day),
    )
    return await cur.fetchone() is not None


async def earliest_done_at(conn: AsyncConnection, kind: str) -> datetime | None:
    """When this job kind first ran to completion, or None if it never has.

    Evidence for a claim that is otherwise a caller's assertion. A report covering
    a period says whether alerting was observing it, and the honest answer is not
    "the enqueuer told me so" -- a scheduled report for a week the queue slept
    through would then declare `available: true, fired: 0`, which is the exact
    hallucination Block 07 section 2.5 forbids. Asking the job log makes the claim
    a fact about what ran.

    **It is the enqueue time, not a completion time**, and the name says `at`
    rather than `finished` for that reason: `job` has `created_at`, `run_after`
    and `locked_at`, and no column records when a handler returned. The gap is a
    scheduler tick plus a handler, so for a question measured in whole days this
    is exact enough -- and rounding it the wrong way would be the safe direction
    anyway, since `created_at` is never later than the run it belongs to.

    One caveat, recorded because nothing enforces it: this depends on `job` rows
    surviving. There is no pruner today. If one is ever written it must not delete
    the earliest done row per kind, or every historical report silently loses its
    ability to say that alerting was running.
    """
    cur = await conn.execute(
        """
        SELECT min(created_at) AS first_done
        FROM job
        WHERE kind = %s AND state = 'done'
        """,
        (kind,),
    )
    row = await cur.fetchone()
    return row["first_done"] if row else None
