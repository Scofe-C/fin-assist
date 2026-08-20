"""The walking-skeleton acceptance, run by pytest instead of by hand.

README's runbook is a person watching six containers for ten minutes. What it
asserts is worth keeping and the watching is not, so this is the same three
claims driven from a test:

  1. one drawdown produces exactly one mail, and it arrives at MailHog over SMTP
  2. one trace id links the evaluation, the transition and the mail
  3. recovery moves the alert to RESOLVED and sends no second mail

Nothing is mocked and no external network is used. What this tier adds over
`tests/contract/test_alert_pipeline.py`, which checks the same behaviour far
faster, is only the process boundaries -- and those are exactly where Unit 5's
two real bugs lived. The trace chain broke because the send ran under the
`send_outbox` job's own traceparent, and no in-process test could see it.

## Why it is slow, and why that is not fixable here

The test waits for the worker's own scheduler rather than enqueuing anything.
Enqueuing would be faster and would test less: the scheduler deciding to run an
evaluation is one of the seams. `evaluate_alerts` runs once a minute and the
condition needs two evaluations (OK -> PENDING, then PENDING -> FIRING), the
outbox holds a fresh mail for 20 seconds for a narrative job that does not exist
yet, and `send_outbox` runs every 30 seconds. Roughly two and a half minutes at
best, so it carries `slow` and stays out of the default gate run.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import psycopg
import pytest

from app.domain.alert_engine import State
from app.store.outbox import NARRATIVE_STATUSES
from app.tracing import trace_id_of

from .conftest import BREACHED, REFERENCE, PriceFeed, Scenario, mail_to_address

pytestmark = [pytest.mark.asyncio, pytest.mark.slow, pytest.mark.e2e]

# Two scheduler ticks plus margin. Generous on purpose: a deadline tight enough
# to be occasionally missed turns a passing system into a flaky suite, and the
# failure it would report -- "no mail arrived" -- is indistinguishable from the
# real defect this test exists to catch.
FIRING_DEADLINE = timedelta(minutes=4)
MAIL_DEADLINE = timedelta(minutes=2)
RESOLVED_DEADLINE = timedelta(minutes=3)
POLL_INTERVAL = 2.0

# A price inside the far side of the hysteresis band: a 3% drawdown clears
# 5% - 1%, so the alert resolves rather than flapping. Decimal throughout, since
# `1 - 3/100` would put a float in the middle of a price.
RECOVERED = REFERENCE - (REFERENCE * Decimal("0.03"))


async def until(
    what: str,
    probe: Callable[[], Awaitable[object | None]],
    deadline: timedelta,
) -> object:
    """Poll `probe` until it returns something, or fail saying what was missing.

    Polling rather than sleeping through the whole wait: the test finishes when
    the system does, and the failure message names the thing that never appeared
    rather than reporting a bare assertion at the end of a fixed sleep.
    """
    limit = time.monotonic() + deadline.total_seconds()
    while time.monotonic() < limit:
        found = await probe()
        if found is not None:
            return found
        await asyncio.sleep(POLL_INTERVAL)
    raise AssertionError(f"timed out after {deadline} waiting for {what}")


async def state_reaching(
    db: psycopg.AsyncConnection, instrument_id: int, wanted: State
) -> str | None:
    cur = await db.execute(
        "SELECT state FROM alert_state WHERE instrument_id = %s", (instrument_id,)
    )
    row = await cur.fetchone()
    return row["state"] if row and row["state"] == wanted else None


# Moved to `conftest.mail_to_address` when the trend acceptance needed it too.
# Kept as a local alias rather than updating every call site, because the name reads
# better at the call sites here and two definitions of "one mail" is the thing being
# avoided, not two names for one definition.
mail_to = mail_to_address


async def test_one_drawdown_produces_exactly_one_mail_across_the_stack(
    db: psycopg.AsyncConnection,
    mailhog: httpx.AsyncClient,
    scenario: Scenario,
    price_feed: PriceFeed,
):
    assert await mail_to(mailhog, scenario.email) == [], "the run's address is not fresh"

    price_feed.set(BREACHED)
    await until(
        f"alert_state on instrument {scenario.instrument_id} to reach FIRING",
        lambda: state_reaching(db, scenario.instrument_id, State.FIRING),
        FIRING_DEADLINE,
    )

    async def any_mail() -> list[dict] | None:
        found = await mail_to(mailhog, scenario.email)
        return found or None

    delivered = await until(f"a mail to {scenario.email}", any_mail, MAIL_DEADLINE)
    assert isinstance(delivered, list)
    assert len(delivered) == 1, f"{len(delivered)} mails for one firing"
    assert "E2E.BTC" in delivered[0]["Content"]["Headers"]["Subject"][0]

    # The outbox row is the system's own record that it sent, and it must agree
    # with the sink. A 'sent' row with an empty inbox would mean SMTP accepted
    # nothing; mail with a 'pending' row would mean we sent twice.
    cur = await db.execute(
        "SELECT o.id, o.state, o.payload, o.traceparent, e.trace_id, "
        "e.from_state, e.to_state "
        "FROM outbox o JOIN alert_event e ON e.id = o.alert_event_id "
        "WHERE e.instrument_id = %s",
        (scenario.instrument_id,),
    )
    rows = await cur.fetchall()
    assert len(rows) == 1
    assert rows[0]["state"] == "sent"
    assert (rows[0]["from_state"], rows[0]["to_state"]) == (State.PENDING, State.FIRING)

    # Unit 28. The narrative job is enqueued by the transaction that wrote the
    # mail, so it exists in the real chain and not only in a contract test.
    cur = await db.execute(
        "SELECT state FROM job WHERE kind = 'enrich_alert_narrative' "
        "AND idempotency_key = %s",
        (f"outbox:{rows[0]['id']}",),
    )
    enrichment = await cur.fetchall()
    assert len(enrichment) == 1, "the firing queued no narrative job"

    # And the claim the whole design exists for: whatever the narrative did, the
    # notification went. Deliberately not asserting that the job *finished* --
    # the mail is sent twenty seconds after it is queued and the job races that
    # window on purpose, so requiring a winner here would make a documented race
    # into a flaky test.
    payload = rows[0]["payload"]
    assert payload["rendered"], "the mail went out with no template body"
    assert payload["narrative_status"] in NARRATIVE_STATUSES
    if payload["narrative_status"] == "ready":
        # The one consistency claim worth making from outside: `ready` is what
        # makes `build_message` append, so a `ready` status with no text -- or
        # text under any other status -- is the pair being out of step.
        assert payload.get("narrative")
    else:
        assert "narrative" not in payload

    # Criterion 2. The mail was sent by a different process from the one that
    # queued it, and this is the hop that was wrong first: `send_outbox` logged
    # under its own job traceparent, so one X-Trace-Id stopped short of the mail.
    assert trace_id_of(rows[0]["traceparent"]) == rows[0]["trace_id"]

    # Criterion 3. Recovery is silent -- the mail count must not move.
    price_feed.set(RECOVERED)
    await until(
        "the alert to resolve after the price recovers",
        lambda: state_reaching(db, scenario.instrument_id, State.RESOLVED),
        RESOLVED_DEADLINE,
    )
    assert len(await mail_to(mailhog, scenario.email)) == 1, "recovery sent a second mail"


async def test_the_scheduler_keeps_enqueuing_both_minute_jobs(
    db: psycopg.AsyncConnection, worker_running: None
):
    """Cheap, and it fails for a different reason than the test above.

    If the scheduler stops enqueuing, the acceptance test times out waiting for
    FIRING and reads as a delivery bug. This one says outright that the two
    scheduled kinds are still being produced and consumed, so a broken scheduler
    and broken delivery are not one symptom.
    """
    since = datetime.now(UTC) - timedelta(minutes=3)
    cur = await db.execute(
        "SELECT kind, count(*) AS n FROM job "
        "WHERE created_at > %s AND state = 'done' GROUP BY kind",
        (since,),
    )
    seen = {row["kind"]: row["n"] for row in await cur.fetchall()}
    assert seen.get("evaluate_alerts"), f"no evaluate_alerts ran in 3 minutes: {seen}"
    assert seen.get("send_outbox"), f"no send_outbox ran in 3 minutes: {seen}"
