"""outbox SQL. No business logic, only statements.

The outbox lives in Postgres so that the alert that fired and the mail that will
report it commit together or not at all (Block 01 section 2). That single
property is the reason the queue is not Celery, and it is worth restating here
because every function below is only interesting in that light: nothing in this
module retries a send, it retries a *row*, and the row was written inside the
same transaction as the `alert_event` it points at.

`dedup_key UNIQUE` is the whole of the idempotency. There is no "have we sent
this already" query, because a repeated insert hits the constraint and becomes a
no-op -- and a constraint cannot be forgotten the way a check can.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

# How long a freshly written mail waits before the sender may pick it up.
#
# There are two windows now, at two sizes, and they are the same mechanism: a mail
# is written **complete** and delayed only so that a job which is allowed to fail
# gets a chance to merge a paragraph into it. What differs is how long that job
# is given, so the constant is per caller rather than shared -- one number sized
# for the shorter budget would silently cut the other pipeline off.
#
# The alert window belongs to `enrich_alert_narrative` (Block 01 section 7), the
# one LLM call on the alert path: if the narrative is ready when the timer expires
# the mail goes out with it, otherwise the plain template goes out on its own. **A
# risk notification is never lost because language generation was slow.** That job
# is given 15 seconds of wall clock inside this 20, which leaves five for the
# runner to pick it up -- and nobody has measured the pickup latency, so losing
# the race is expected rather than exceptional. Losing it costs a paragraph.
NARRATIVE_WINDOW = timedelta(seconds=20)

# The report window, and it is derived rather than chosen.
#
# `report_narrative` gets `PRESETS["report"].max_wall_ms` = 180s, the worker polls
# every 15s, and `send_outbox` runs on a 30-second bucket. So one attempt cannot
# take longer than 195 seconds from the moment the row is written, and five
# minutes clears that with slack for the sender's own bucket.
#
# **Sized for one attempt, not for a retry ladder**, because there is no ladder:
# `run_turn` is total, so a model fault comes back as a `TurnResult` and the
# handler returns cleanly -- the runner marks the job done and never tries again.
# Sizing for a backoff the code does not walk would delay every report mail for a
# retry that cannot happen.
#
# It is also as long as it should get for a second reason. `fin_outbox_pending`
# is Block 01 section 8's "alerts are not being delivered" gauge, and a report
# mail sitting `pending` on purpose is a reading of 1 with nothing wrong. Twenty
# seconds twice a day is invisible; five minutes twice a month is a blip somebody
# can be told about. Ten would have been a shift.
REPORT_NARRATIVE_WINDOW = timedelta(minutes=5)

# `payload.narrative_status`, the closed set Block 02 section 6 fixed and no code
# held until now. Four values because four things happen, and two of them look
# alike only if you stop reading:
#
#   pending   a narrative job is queued. Nothing has been tried.
#   ready     it ran, it verified, and `build_message` will append it.
#   failed    it ran and did not deliver -- refused, timed out, or withheld.
#   skipped   no attempt was made at all, because no model is configured.
#
# `failed` and `skipped` differ in whether a model was asked, which decides where
# somebody looks: at the run, or at the environment. There is no CHECK on the
# column because there is no column -- this lives inside a jsonb payload, so this
# tuple is the constraint.
NARRATIVE_STATUSES: tuple[str, ...] = ("pending", "ready", "failed", "skipped")

# Mirrors job.max_attempts. Past this the row is abandoned rather than retried
# forever -- a permanently unreachable SMTP server should show up as a stuck
# metric, not as an infinite retry loop.
MAX_ATTEMPTS = 5


@dataclass(frozen=True, slots=True)
class Mail:
    id: int
    dedup_key: str
    channel: str
    payload: dict[str, Any]
    traceparent: str
    attempts: int


async def enqueue(
    conn: AsyncConnection,
    *,
    dedup_key: str,
    channel: str,
    payload: dict[str, Any],
    traceparent: str,
    alert_event_id: int | None = None,
    delay: timedelta = NARRATIVE_WINDOW,
) -> int | None:
    """Queue one notification. Returns its id, or None if it was already queued.

    None is the normal, expected outcome of a replayed evaluation, not an error.
    The job runner is at-least-once, so the same alert transition can be
    processed twice; the second insert collides on `dedup_key` and no second
    row exists. This dedups rows, not sends: the sender is at-least-once.
    """
    cur = await conn.execute(
        """
        INSERT INTO outbox (dedup_key, channel, payload, traceparent,
                            alert_event_id, next_attempt_at)
        VALUES (%s, %s, %s, %s, %s, now() + %s)
        ON CONFLICT (dedup_key) DO NOTHING
        RETURNING id
        """,
        (dedup_key, channel, Jsonb(payload), traceparent, alert_event_id, delay),
    )
    row = await cur.fetchone()
    return row["id"] if row else None


@dataclass(frozen=True, slots=True)
class Enrichable:
    """A queued mail, as the narrative job needs to see it.

    Separate from `Mail` because it carries `state`, which `claim_due` never has
    to ask about -- it selects on it. The narrative job is the only reader that
    finds a row and then has to decide whether it is still allowed to touch it.
    """

    id: int
    payload: dict[str, Any]
    state: str


async def for_enrichment(conn: AsyncConnection, outbox_id: int) -> Enrichable | None:
    """Read one mail by id. None means the row is gone, not that it was sent.

    No lock: the narrative job reads the body, spends up to fifteen seconds on a
    model, and only then writes. Holding a row lock across that would block the
    sender for the whole window, which is the one thing this design promises not
    to do. `attach_narrative` carries the expectation instead.
    """
    cur = await conn.execute(
        "SELECT id, payload, state FROM outbox WHERE id = %s",
        (outbox_id,),
    )
    row = await cur.fetchone()
    return Enrichable(**row) if row else None


async def attach_narrative(
    conn: AsyncConnection,
    outbox_id: int,
    *,
    narrative: str | None,
    status: str,
) -> bool:
    """Merge a narrative into a mail that has not gone out. Returns whether it did.

    Compare-and-set on `state`, for the reason `alert_state.upsert_state` is one:
    two writers, no shared lock, so the write has to carry the expectation. The
    sender may claim this row at any moment during the model call, and a mail is
    not editable after it is sent.

    **A False return is the tripwire of this whole design.** It means the
    narrative arrived after the mail left, which is a lost race rather than an
    error -- and the only failure mode here that is otherwise completely silent.
    The caller logs it; the alternative is a feature that quietly stops working
    and a green test suite.

    `payload || jsonb` rather than `jsonb_set`: the merge is at the top level and
    both keys are written together, so a status without its narrative -- or the
    reverse -- is not a state this function can produce.
    """
    if status not in NARRATIVE_STATUSES:
        raise ValueError(f"narrative_status must be one of {NARRATIVE_STATUSES}: {status!r}")
    patch: dict[str, Any] = {"narrative_status": status}
    if narrative is not None:
        patch["narrative"] = narrative
    cur = await conn.execute(
        "UPDATE outbox SET payload = payload || %s WHERE id = %s AND state = 'pending'",
        (Jsonb(patch), outbox_id),
    )
    return cur.rowcount == 1


async def claim_due(conn: AsyncConnection, limit: int) -> list[Mail]:
    """Lock the rows this transaction will try to send.

    FOR UPDATE SKIP LOCKED rather than a `state='sending'` column: the lock is
    released by the transaction ending, however it ends, so a crashed sender
    needs no reaper. A status column would need one, and would leave rows stuck
    in 'sending' after a SIGKILL.
    """
    cur = await conn.execute(
        """
        SELECT id, dedup_key, channel, payload, traceparent, attempts
        FROM outbox
        WHERE state = 'pending' AND next_attempt_at <= now()
        ORDER BY next_attempt_at
        FOR UPDATE SKIP LOCKED
        LIMIT %s
        """,
        (limit,),
    )
    return [Mail(**row) for row in await cur.fetchall()]


async def mark_sent(conn: AsyncConnection, mail_id: int) -> None:
    await conn.execute(
        "UPDATE outbox SET state='sent', sent_at=now(), attempts=attempts+1 WHERE id=%s",
        (mail_id,),
    )


async def mark_failed(
    conn: AsyncConnection, mail_id: int, error: str, *, permanent: bool = False
) -> str:
    """Record a failed send. Returns the resulting state.

    The same two-way split the job runner uses. A rejected recipient is
    permanent and must not burn five retries pretending otherwise; a refused
    connection is transient and backs off. Exhausting the budget is 'abandoned'
    rather than 'failed', so "we gave up" and "this can never work" stay
    distinguishable in the table -- one is an infrastructure problem, the other
    is a configuration problem, and they have different fixes.
    """
    if permanent:
        await conn.execute(
            "UPDATE outbox SET state='failed', attempts=attempts+1, last_error=%s WHERE id=%s",
            (error, mail_id),
        )
        return "failed"

    cur = await conn.execute(
        """
        UPDATE outbox
        SET attempts = attempts + 1,
            last_error = %s,
            state = CASE WHEN attempts + 1 >= %s THEN 'abandoned' ELSE 'pending' END,
            next_attempt_at = now() + make_interval(secs => least(300, 30 * (attempts + 1)))
        WHERE id = %s
        RETURNING state
        """,
        (error, MAX_ATTEMPTS, mail_id),
    )
    row = await cur.fetchone()
    return row["state"]


async def pending_depth(conn: AsyncConnection) -> int:
    """Rows waiting to be sent. Exported as `fin_outbox_pending`.

    Block 01 section 8 names it directly: a blocked outbox means alerts are not
    being delivered, and nothing else in the system notices -- the evaluation
    succeeded, the event was recorded, and the user heard nothing.
    """
    cur = await conn.execute("SELECT count(*) AS n FROM outbox WHERE state = 'pending'")
    row = await cur.fetchone()
    return row["n"]


@dataclass(frozen=True, slots=True)
class Notification:
    """One queued or delivered mail, as the alerts page needs to describe it.

    Not `Mail`: that carries the payload and the traceparent because the sender
    needs them, and a page needs neither. What a page needs is the four states
    and three instants, which `Mail` does not carry at all.

    The keys are deliberately absent -- they are the dictionary key `latest_by_alert`
    returns, and carrying them twice invites the two copies to disagree.
    """

    state: str
    created_at: datetime
    next_attempt_at: datetime
    sent_at: datetime | None
    attempts: int


async def latest_by_alert(
    conn: AsyncConnection, user_id: int
) -> dict[tuple[int, int | None], Notification]:
    """The newest notification per alert, keyed (rule, instrument).

    `page-alerts.md` names the behaviour this exists for: between a firing and
    the mail leaving there is a silence, and the page must show `notification
    queued` for the whole of it rather than *sent* or nothing. The silence is
    real and it is 20 seconds -- `NARRATIVE_WINDOW` is added to `next_attempt_at`
    at enqueue time, so the row is deliberately not due yet -- plus up to the
    half-minute bucket the `send_outbox` job runs on.

    Four states come back untouched rather than folded into a boolean. `failed`
    and `abandoned` are the two a reader most needs and a boolean would lose: a
    mail that will never arrive looks exactly like one that has not arrived yet,
    which is this project's oldest invariant pointed at a queue.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (e.alert_rule_id, e.instrument_id)
               e.alert_rule_id, e.instrument_id,
               o.state, o.created_at, o.next_attempt_at, o.sent_at, o.attempts
        FROM outbox      o
        JOIN alert_event e ON e.id = o.alert_event_id
        JOIN alert_rule  r ON r.id = e.alert_rule_id
        WHERE r.user_id = %s
        ORDER BY e.alert_rule_id, e.instrument_id, o.created_at DESC, o.id DESC
        """,
        (user_id,),
    )
    out: dict[tuple[int, int | None], Notification] = {}
    for row in await cur.fetchall():
        key = (row["alert_rule_id"], row["instrument_id"])
        out[key] = Notification(
            state=row["state"],
            created_at=row["created_at"],
            next_attempt_at=row["next_attempt_at"],
            sent_at=row["sent_at"],
            attempts=row["attempts"],
        )
    return out
