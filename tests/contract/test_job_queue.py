"""Job queue behaviour against a real Postgres.

The claims here cannot be tested against a mock, because every one of them is a
property of Postgres rather than of our code: SKIP LOCKED, NULLs in a unique
constraint, and the CASE that decides dead-versus-requeue all live in SQL.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.store import jobs as job_store

TRACEPARENT = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"


async def _enqueue(conn, kind="ensure_partitions", **kw):
    return await job_store.enqueue(conn, kind, {}, TRACEPARENT, **kw)


@pytest.fixture(autouse=True)
async def empty_queue(conn: psycopg.AsyncConnection):
    """Start every test from an empty queue.

    Inside the fixture's transaction this is free and it is rolled back with
    everything else. It makes each test independent of ordering, which matters
    because dequeue takes the oldest due row -- a leftover from another test
    would be claimed instead of the one under test, and the assertion failure
    would point at the wrong thing entirely.
    """
    await conn.execute("DELETE FROM job")


# -- enqueue / idempotency ----------------------------------------------------

async def test_enqueue_returns_id_then_none_for_the_same_bucket(
    conn: psycopg.AsyncConnection,
) -> None:
    """The return value is how the scheduler tells "inserted" from "already
    there", and it logs only the former."""
    first = await _enqueue(conn, idempotency_key="2026-08")
    second = await _enqueue(conn, idempotency_key="2026-08")
    assert isinstance(first, int)
    assert second is None


async def test_same_key_under_a_different_kind_is_a_different_job(
    conn: psycopg.AsyncConnection,
) -> None:
    """Under the original global UNIQUE(idempotency_key) the second insert was
    swallowed by DO NOTHING and that job silently never ran."""
    a = await _enqueue(conn, kind="daily_bars", idempotency_key="2026-08-05")
    b = await _enqueue(conn, kind="daily_fx", idempotency_key="2026-08-05")
    assert a is not None and b is not None and a != b


async def test_null_keys_never_collide(conn: psycopg.AsyncConnection) -> None:
    a = await _enqueue(conn, kind="enrich_alert_narrative")
    b = await _enqueue(conn, kind="enrich_alert_narrative")
    assert a is not None and b is not None and a != b


# -- dequeue ------------------------------------------------------------------

async def test_dequeue_claims_marks_running_and_counts_the_attempt(
    conn: psycopg.AsyncConnection,
) -> None:
    job_id = await _enqueue(conn, idempotency_key="claim")
    job = await job_store.dequeue(conn, "worker-a")
    assert job is not None and job.id == job_id
    assert job.attempts == 1

    cur = await conn.execute(
        "SELECT state, locked_by, locked_at FROM job WHERE id=%s", (job_id,)
    )
    row = await cur.fetchone()
    assert row["state"] == "running"
    assert row["locked_by"] == "worker-a"
    assert row["locked_at"] is not None


async def test_dequeue_returns_none_on_an_empty_queue(conn: psycopg.AsyncConnection) -> None:
    """None, not an exception and not a sentinel job -- the consumer loop uses
    it to decide there is nothing to do."""
    await conn.execute("DELETE FROM job")
    assert await job_store.dequeue(conn, "worker-a") is None


async def test_job_not_yet_due_is_not_claimed(conn: psycopg.AsyncConnection) -> None:
    """run_after is what makes retry backoff and the daily chain work at all."""
    await conn.execute("DELETE FROM job")
    await _enqueue(
        conn, idempotency_key="future", run_after=datetime.now(UTC) + timedelta(hours=1)
    )
    assert await job_store.dequeue(conn, "worker-a") is None


RACE_KIND = "__race_test__"


async def test_two_workers_never_claim_the_same_job(db_url: str) -> None:
    """The point of FOR UPDATE SKIP LOCKED.

    Two genuinely concurrent transactions are required, so this is the one test
    here that has to commit. Without SKIP LOCKED the second worker would block
    on the first worker's row rather than move past it, and the test would hang
    instead of failing -- which is why the assertion is on distinct ids and not
    on a timeout.

    It uses its own connections and its own job kind so the committed rows can
    be deleted precisely in a finally, keeping the "contract tests leave no data
    behind" property that every other test here gets from the rollback fixture.
    """
    rows = psycopg.rows.dict_row
    setup = await psycopg.AsyncConnection.connect(db_url, row_factory=rows)
    a = await psycopg.AsyncConnection.connect(db_url, row_factory=rows)
    b = await psycopg.AsyncConnection.connect(db_url, row_factory=rows)
    try:
        for i in range(2):
            await _enqueue(setup, kind=RACE_KIND, idempotency_key=f"race-{i}")
        await setup.commit()

        first = await job_store.dequeue(a, "worker-a")
        second = await job_store.dequeue(b, "worker-b")
        assert first is not None, "worker-a claimed nothing"
        assert second is not None, "worker-b claimed nothing -- SKIP LOCKED not in effect?"
        assert first.id != second.id, "two workers claimed the same job"
        await a.rollback()
        await b.rollback()
    finally:
        await a.close()
        await b.close()
        await setup.execute("DELETE FROM job WHERE kind = %s", (RACE_KIND,))
        await setup.commit()
        await setup.close()


# -- completion and failure ---------------------------------------------------

async def test_mark_done_clears_the_lock(conn: psycopg.AsyncConnection) -> None:
    job_id = await _enqueue(conn, idempotency_key="done")
    await job_store.dequeue(conn, "worker-a")
    assert await job_store.mark_done(conn, job_id, "worker-a") is True

    cur = await conn.execute(
        "SELECT state, locked_by, locked_at FROM job WHERE id=%s", (job_id,)
    )
    row = await cur.fetchone()
    assert row["state"] == "done"
    assert row["locked_by"] is None and row["locked_at"] is None


async def test_transient_failure_requeues_with_a_later_run_after(
    conn: psycopg.AsyncConnection,
) -> None:
    job_id = await _enqueue(conn, idempotency_key="transient")
    await job_store.dequeue(conn, "worker-a")
    retry_at = datetime.now(UTC) + timedelta(minutes=2)

    state = await job_store.mark_failed(
        conn, job_id, "boom", worker="worker-a", retry_at=retry_at
    )
    assert state == "queued"

    cur = await conn.execute(
        "SELECT run_after, last_error, locked_by FROM job WHERE id=%s", (job_id,)
    )
    row = await cur.fetchone()
    assert row["run_after"] > datetime.now(UTC)
    assert row["last_error"] == "boom"
    assert row["locked_by"] is None


async def test_a_partial_failure_is_readable_on_a_job_that_still_succeeded(
    conn: psycopg.AsyncConnection,
) -> None:
    """A `done` row can carry a note, and `mark_done` afterwards must not erase it.

    The ordering is the claim the docstring makes: the handler writes the note, the
    runner calls `mark_done` on the same connection, and both are in the transaction the
    runner commits. If `mark_done` were a whole-row write the note would vanish and the
    only symptom would be a `done` row that looks exactly like a clean one -- which is
    the shape of the defect this function exists to remove.
    """
    job_id = await _enqueue(conn, idempotency_key="partial")
    await job_store.dequeue(conn, "worker-a")

    await job_store.note_partial_failure(conn, job_id, "partial: 12 bars written; ['x']")
    assert await job_store.mark_done(conn, job_id, "worker-a") is True

    cur = await conn.execute(
        "SELECT state, attempts, last_error, locked_by FROM job WHERE id=%s", (job_id,)
    )
    row = await cur.fetchone()
    assert row["state"] == "done", "a partial failure is not a failed job"
    assert row["last_error"] == "partial: 12 bars written; ['x']"
    assert row["locked_by"] is None
    assert row["attempts"] == 1, "noting a partial failure must not consume the budget"


async def test_permanent_failure_goes_straight_to_dead(
    conn: psycopg.AsyncConnection,
) -> None:
    """retry_at=None is how a bad payload is routed.

    Retrying a shape mismatch burns five attempts over an hour and delays the
    signal that something is structurally wrong.
    """
    job_id = await _enqueue(conn, idempotency_key="permanent")
    await job_store.dequeue(conn, "worker-a")

    state = await job_store.mark_failed(
        conn, job_id, "bad payload", worker="worker-a", retry_at=None
    )
    assert state == "dead"

    cur = await conn.execute("SELECT attempts, last_error FROM job WHERE id=%s", (job_id,))
    row = await cur.fetchone()
    assert row["attempts"] == 1, "a permanent failure must not consume the retry budget"
    assert "bad payload" in row["last_error"]


async def test_exhausting_max_attempts_turns_the_job_dead(
    conn: psycopg.AsyncConnection,
) -> None:
    job_id = await _enqueue(conn, idempotency_key="exhaust", max_attempts=2)
    retry_at = datetime.now(UTC) - timedelta(seconds=1)

    await job_store.dequeue(conn, "worker-a")
    assert await job_store.mark_failed(
        conn, job_id, "1", worker="worker-a", retry_at=retry_at
    ) == "queued"

    await job_store.dequeue(conn, "worker-a")
    assert await job_store.mark_failed(
        conn, job_id, "2", worker="worker-a", retry_at=retry_at
    ) == "dead"


# -- reaper -------------------------------------------------------------------

async def test_reaper_reclaims_a_lock_left_by_a_dead_worker(
    conn: psycopg.AsyncConnection,
) -> None:
    """Crash recovery, in its entirety."""
    job_id = await _enqueue(conn, idempotency_key="reap")
    await job_store.dequeue(conn, "worker-that-died")
    await conn.execute(
        "UPDATE job SET locked_at = now() - interval '10 minutes' WHERE id=%s", (job_id,)
    )

    assert await job_store.reap_stale(conn) == job_store.Reaped(requeued=1, dead=0)
    cur = await conn.execute("SELECT state, attempts, locked_by FROM job WHERE id=%s", (job_id,))
    row = await cur.fetchone()
    assert row["state"] == "queued"
    assert row["locked_by"] is None
    assert row["attempts"] == 1, (
        "the reaper must not re-count the attempt; counting it twice would burn "
        "max_attempts on a single crash loop"
    )


async def test_reaper_leaves_a_freshly_locked_job_alone(
    conn: psycopg.AsyncConnection,
) -> None:
    """Reclaiming a merely slow job would run it twice concurrently, which is
    worse than reclaiming it late."""
    await _enqueue(conn, idempotency_key="fresh")
    await job_store.dequeue(conn, "worker-a")
    assert await job_store.reap_stale(conn) == job_store.Reaped(requeued=0, dead=0)


async def _expire(conn: psycopg.AsyncConnection, job_id: int) -> None:
    await conn.execute(
        "UPDATE job SET locked_at = now() - interval '10 minutes' WHERE id=%s", (job_id,)
    )


async def test_reaper_buries_a_job_that_keeps_killing_its_worker(
    conn: psycopg.AsyncConnection,
) -> None:
    """A job that crashes its worker never reaches mark_failed, so the reaper is the
    only place the cap can bite. Without it this loops for ever."""
    job_id = await _enqueue(conn, idempotency_key="poison", max_attempts=3)

    outcomes = []
    for _ in range(3):
        assert await job_store.dequeue(conn, "worker-that-dies") is not None
        await _expire(conn, job_id)
        outcomes.append(await job_store.reap_stale(conn))

    assert outcomes == [
        job_store.Reaped(requeued=1, dead=0),
        job_store.Reaped(requeued=1, dead=0),
        job_store.Reaped(requeued=0, dead=1),
    ]
    cur = await conn.execute("SELECT state, attempts, last_error FROM job WHERE id=%s", (job_id,))
    row = await cur.fetchone()
    assert row["state"] == "dead" and row["attempts"] == 3
    assert row["last_error"] == job_store.REAPED_ERROR
    assert await job_store.dequeue(conn, "worker-a") is None


async def _taken_over(conn: psycopg.AsyncConnection) -> int:
    """worker-a claims a job, its lease expires, worker-b claims it again."""
    job_id = await _enqueue(conn, idempotency_key="fence")
    await job_store.dequeue(conn, "worker-a")
    await _expire(conn, job_id)
    await job_store.reap_stale(conn)
    claimed = await job_store.dequeue(conn, "worker-b")
    assert claimed is not None and claimed.id == job_id
    return job_id


async def _row(conn: psycopg.AsyncConnection, job_id: int):
    cur = await conn.execute(
        "SELECT state, locked_by, last_error FROM job WHERE id=%s", (job_id,)
    )
    return await cur.fetchone()


async def test_mark_done_from_a_worker_that_lost_the_lease_writes_nothing(
    conn: psycopg.AsyncConnection,
) -> None:
    job_id = await _taken_over(conn)
    assert await job_store.mark_done(conn, job_id, "worker-a") is False
    row = await _row(conn, job_id)
    assert row["state"] == "running" and row["locked_by"] == "worker-b"


async def test_mark_failed_from_a_worker_that_lost_the_lease_writes_nothing(
    conn: psycopg.AsyncConnection,
) -> None:
    job_id = await _taken_over(conn)
    retry_at = datetime.now(UTC) + timedelta(minutes=2)
    for at in (retry_at, None):
        assert await job_store.mark_failed(
            conn, job_id, "late", worker="worker-a", retry_at=at
        ) is None
    row = await _row(conn, job_id)
    assert row["state"] == "running" and row["locked_by"] == "worker-b"
    assert row["last_error"] == job_store.REAPED_ERROR


async def test_a_lease_revoked_but_not_yet_reclaimed_is_still_lost(
    conn: psycopg.AsyncConnection,
) -> None:
    """Between the reap and the next claim the row is 'queued' with no owner; the
    old worker must not be able to finish it in that gap either."""
    job_id = await _enqueue(conn, idempotency_key="gap")
    await job_store.dequeue(conn, "worker-a")
    await _expire(conn, job_id)
    await job_store.reap_stale(conn)
    assert await job_store.mark_done(conn, job_id, "worker-a") is False
    assert (await _row(conn, job_id))["state"] == "queued"


# -- observability ------------------------------------------------------------

async def test_queue_depth_zero_fills_every_state(conn: psycopg.AsyncConnection) -> None:
    """A series that vanishes at zero is indistinguishable from one that was
    never exported, and an alert rule cannot tell those apart."""
    await conn.execute("DELETE FROM job")
    depth = await job_store.queue_depth(conn)
    assert set(depth) == {"queued", "running", "done", "failed", "dead"}
    assert all(v == 0 for v in depth.values())


async def test_oldest_queued_age_is_none_when_nothing_is_due(
    conn: psycopg.AsyncConnection,
) -> None:
    """None is not 0: "nothing waiting" and "waiting zero seconds" are
    different observations."""
    await conn.execute("DELETE FROM job")
    assert await job_store.oldest_queued_age_seconds(conn) is None

    await _enqueue(conn, idempotency_key="age")
    assert await job_store.oldest_queued_age_seconds(conn) is not None


async def test_is_kind_done_is_the_daily_chain_prerequisite_check(
    conn: psycopg.AsyncConnection,
) -> None:
    day = datetime(2026, 8, 5, tzinfo=UTC).date()
    job_id = await _enqueue(conn, kind="daily_bars", idempotency_key="chain", trading_day=day)

    assert await job_store.is_kind_done(conn, "daily_bars", day) is False
    await job_store.dequeue(conn, "worker-a")
    await job_store.mark_done(conn, job_id, "worker-a")
    assert await job_store.is_kind_done(conn, "daily_bars", day) is True
    assert await job_store.is_kind_done(conn, "daily_bars", day - timedelta(days=1)) is False


@pytest.mark.parametrize("state", ["queued", "running", "failed", "dead"])
async def test_is_kind_done_is_false_for_every_non_done_state(
    conn: psycopg.AsyncConnection, state: str
) -> None:
    """A dead prerequisite must not look satisfied; the dependent job has to
    stay blocked rather than run on missing data."""
    day = datetime(2026, 8, 5, tzinfo=UTC).date()
    job_id = await _enqueue(
        conn, kind="daily_bars", idempotency_key=f"state-{state}", trading_day=day
    )
    await conn.execute("UPDATE job SET state=%s WHERE id=%s", (state, job_id))
    assert await job_store.is_kind_done(conn, "daily_bars", day) is False
