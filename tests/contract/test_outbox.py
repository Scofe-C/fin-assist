"""The outbox, against real Postgres. No socket is ever opened.

The sender takes an injected `Sender`, so every test here exercises the real SQL
and the real branching while delivery is a function that either returns or
raises. What is being checked is the part that has to be right for a mail not to
be lost or duplicated: the unique key, the claim, and which failures are worth
retrying.
"""

from __future__ import annotations

from datetime import timedelta
from email.message import EmailMessage

import psycopg
import pytest
import pytest_asyncio

from app.services import outbox as sender
from app.store import outbox as outbox_store
from app.tracing import new_traceparent

PAYLOAD = {
    "to": "dev@localhost",
    "subject": "[fin-assist] test",
    "rendered": "body",
    "narrative_status": "skipped",
}


@pytest_asyncio.fixture(autouse=True)
async def clean_outbox(conn: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """Empty the outbox inside every test's transaction.

    Every test in this file counts something -- rows claimed, mails sent, depth
    -- and a developer running the compose stack has a worker committing and
    draining real rows every 30 seconds. Rollback undoes what the test wrote; it
    does not hide what the worker committed, and `send_pending` will happily
    deliver somebody else's row and wreck the count.

    Autouse rather than per-test, after two attempts at picking which tests
    needed it and getting it wrong both times. The DELETE lives inside the
    test's own transaction, so the rows return when it rolls back.
    """
    await conn.execute("DELETE FROM outbox")
    return conn


async def queue(conn: psycopg.AsyncConnection, key: str, **kw) -> int | None:
    return await outbox_store.enqueue(
        conn,
        dedup_key=key,
        channel="email",
        payload=PAYLOAD,
        traceparent=new_traceparent(),
        **kw,
    )


async def row(conn: psycopg.AsyncConnection, mail_id: int) -> dict:
    cur = await conn.execute(
        "SELECT state, attempts, last_error, sent_at, next_attempt_at FROM outbox WHERE id=%s",
        (mail_id,),
    )
    return await cur.fetchone()


def collector(sent: list[EmailMessage]):
    def deliver(message: EmailMessage) -> None:
        sent.append(message)

    return deliver


def refuse(exc: Exception):
    def deliver(message: EmailMessage) -> None:
        raise exc

    return deliver


@pytest.mark.asyncio
async def test_the_same_key_cannot_be_queued_twice(conn: psycopg.AsyncConnection):
    """The entire idempotency mechanism. Not a check, a constraint -- a check
    can be forgotten by the next caller."""
    first = await queue(conn, "dedup-a", delay=timedelta(0))
    second = await queue(conn, "dedup-a", delay=timedelta(0))
    assert first is not None
    assert second is None


@pytest.mark.asyncio
async def test_a_fresh_mail_waits_for_the_narrative_window(conn: psycopg.AsyncConnection):
    """The 20-second delay is real and will make the first pass of any manual
    run look like nothing happened. Asserted so it is a documented behaviour
    rather than a surprise."""
    await queue(conn, "dedup-window")
    assert await outbox_store.claim_due(conn, 10) == []


@pytest.mark.asyncio
async def test_a_due_mail_is_sent_and_marked(conn: psycopg.AsyncConnection):
    mail_id = await queue(conn, "dedup-send", delay=timedelta(0))
    sent: list[EmailMessage] = []

    result = await sender.send_pending(conn, sender=collector(sent))

    assert (result.claimed, result.sent) == (1, 1)
    assert len(sent) == 1
    assert sent[0]["To"] == "dev@localhost"
    stored = await row(conn, mail_id)
    assert stored["state"] == "sent"
    assert stored["sent_at"] is not None


@pytest.mark.asyncio
async def test_a_sent_mail_is_not_sent_again(conn: psycopg.AsyncConnection):
    await queue(conn, "dedup-once", delay=timedelta(0))
    sent: list[EmailMessage] = []

    await sender.send_pending(conn, sender=collector(sent))
    await sender.send_pending(conn, sender=collector(sent))

    assert len(sent) == 1


@pytest.mark.asyncio
async def test_a_transient_failure_backs_off_and_stays_pending(conn: psycopg.AsyncConnection):
    """A refused connection is the mail server being down. It will work later,
    and abandoning the mail would lose a risk notification over a restart."""
    mail_id = await queue(conn, "dedup-transient", delay=timedelta(0))

    result = await sender.send_pending(conn, sender=refuse(OSError("connection refused")))

    assert result.retried == 1
    stored = await row(conn, mail_id)
    assert stored["state"] == "pending"
    assert stored["attempts"] == 1
    assert "connection refused" in stored["last_error"]
    # Backed off, so the next pass 30 seconds from now does not simply retry.
    assert await outbox_store.claim_due(conn, 10) == []


@pytest.mark.asyncio
async def test_a_permanent_failure_does_not_burn_the_retry_budget(
    conn: psycopg.AsyncConnection,
):
    """The same two-way split the job runner uses. A rejected recipient will
    never be accepted, and retrying it five times only delays the moment
    somebody notices the address is wrong."""
    mail_id = await queue(conn, "dedup-permanent", delay=timedelta(0))

    result = await sender.send_pending(
        conn, sender=refuse(sender.PermanentSendError("550 no such user"))
    )

    assert result.permanent == 1
    stored = await row(conn, mail_id)
    assert stored["state"] == "failed"
    assert stored["attempts"] == 1


@pytest.mark.asyncio
async def test_the_retry_budget_ends_in_abandoned_not_failed(conn: psycopg.AsyncConnection):
    """'abandoned' means we gave up; 'failed' means it can never work. They have
    different fixes, so they must not share a value."""
    mail_id = await queue(conn, "dedup-exhausted", delay=timedelta(0))

    for _ in range(outbox_store.MAX_ATTEMPTS):
        await outbox_store.mark_failed(conn, mail_id, "smtp down")

    assert (await row(conn, mail_id))["state"] == "abandoned"


@pytest.mark.asyncio
async def test_one_bad_recipient_does_not_stop_the_batch(conn: psycopg.AsyncConnection):
    """Sent one row at a time for exactly this reason."""
    await queue(conn, "dedup-batch-1", delay=timedelta(0))
    await queue(conn, "dedup-batch-2", delay=timedelta(0))
    calls: list[EmailMessage] = []

    def deliver(message: EmailMessage) -> None:
        calls.append(message)
        if len(calls) == 1:
            raise sender.PermanentSendError("550 no such user")

    result = await sender.send_pending(conn, sender=deliver)

    assert (result.claimed, result.sent, result.permanent) == (2, 1, 1)


@pytest.mark.asyncio
async def test_an_unrenderable_payload_does_not_block_every_other_mail(
    conn: psycopg.AsyncConnection,
):
    """The poison pill. Rendering used to happen before the try, so a payload
    missing a field escaped the handler, rolled the transaction back, and left
    the row `pending` with its original `next_attempt_at` -- meaning the next
    pass claimed the same row first and died the same way. One bad row would
    have stopped all delivery, permanently and silently apart from a climbing
    `fin_outbox_pending`.

    It becomes reachable the moment `enrich_alert_narrative` starts writing into
    `payload`, which is Block 07.
    """
    await outbox_store.enqueue(
        conn,
        dedup_key="dedup-unrenderable",
        channel="email",
        payload={"subject": "no recipient"},
        traceparent=new_traceparent(),
        delay=timedelta(0),
    )
    good_id = await queue(conn, "dedup-after-the-bad-one", delay=timedelta(0))
    sent: list[EmailMessage] = []

    result = await sender.send_pending(conn, sender=collector(sent))

    assert (result.claimed, result.sent, result.permanent) == (2, 1, 1)
    assert len(sent) == 1
    assert (await row(conn, good_id))["state"] == "sent"
    # Permanent, not retried: a missing field will still be missing in 30s.
    assert await outbox_store.claim_due(conn, 10) == []


@pytest.mark.asyncio
async def test_the_send_is_logged_under_the_alerts_trace_not_its_own(conn: psycopg.AsyncConnection):
    """The last hop of the chain, and the one that was wrong first.

    `send_outbox` runs on its own schedule with its own traceparent, so logging
    the send under it would break the acceptance criterion -- one X-Trace-Id
    grepping out the tick, the transition and the mail. The send borrows the
    trace of the evaluation that queued the row, then hands the context back.
    """
    from app.tracing import current, new_traceparent, set_current, trace_id_of

    alert_trace = new_traceparent()
    await outbox_store.enqueue(
        conn,
        dedup_key="dedup-trace",
        channel="email",
        payload=PAYLOAD,
        traceparent=alert_trace,
        delay=timedelta(0),
    )

    job_trace = new_traceparent()
    set_current(job_trace)
    seen: list[str] = []

    def deliver(message: EmailMessage) -> None:
        seen.append(current())

    await sender.send_pending(conn, sender=deliver)

    assert trace_id_of(seen[0]) == trace_id_of(alert_trace)
    assert seen[0] != alert_trace, "should be a child span, not the same span"
    assert current() == job_trace, "the job's own context was not restored"


@pytest.mark.asyncio
async def test_pending_depth_counts_what_is_waiting(conn: psycopg.AsyncConnection):
    """`fin_outbox_pending`. A stuck outbox is silent everywhere else: the
    evaluation succeeded, the event was written, and nobody was told."""
    before = await outbox_store.pending_depth(conn)
    await queue(conn, "dedup-depth", delay=timedelta(0))
    assert await outbox_store.pending_depth(conn) == before + 1

    await sender.send_pending(conn, sender=collector([]))
    assert await outbox_store.pending_depth(conn) == before
