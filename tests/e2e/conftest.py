"""Fixtures for the end-to-end tier. The compose stack does the work.

The other two tiers stop at a process boundary. `tests/unit` runs with nothing
started; `tests/contract` talks to real Postgres and real Redis but calls the
services in-process, so every job boundary is a function call. That is why the
trace bug in Unit 5 survived a green contract suite: `send_outbox` logging under
its own traceparent is only wrong once the send happens in a different process
from the evaluation, and no in-process test can be in two processes.

So this tier asserts nothing about arithmetic and everything about the seams:

  * the `worker` container's scheduler enqueues an evaluation we did not enqueue
  * its `evaluate_alerts` reads a last price this process wrote to Redis
  * its `send_outbox` opens a real SMTP connection to MailHog
  * one trace id survives all three

## Three things it does differently from the contract tier, on purpose

**Redis database 0, not 15.** `tests/contract/conftest.py` points at database 15
so a test run cannot wipe the last prices the streamer just wrote. Here the whole
point is that another process reads what we write, and the worker reads database
0. Safe only because the instrument id is created fresh, so there is no key to
collide with -- not because the convention got weaker.

**It commits.** Rollback isolation is unavailable: a transaction the worker
cannot see is a transaction that proves nothing. So the data is committed and
removed by hand afterwards, scoped to the ids this tier created. Never a bare
`DELETE FROM outbox` -- a developer's own worker is inserting into these tables
while the test runs, and LESSONS.md M6 stops being theoretical the moment the
deletes are real.

**A unique recipient per run rather than an emptied inbox.** The runbook clears
MailHog first and counts every message. That is right for a human watching one
run and wrong here: the dev stack's own seeded rule delivers mail too, and
deleting a developer's inbox as a side effect of running the suite is rude. Each
run invents an address, so "exactly one mail" is asserted about mail that only
this run could have produced. Same lesson as M7, arrived at from the other side.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import psycopg
import pytest
import pytest_asyncio
import redis.exceptions
from psycopg.rows import dict_row
from redis.asyncio import Redis

from app.domain.ticks import Tick
from app.store import lastprice

DEFAULT_DB = "postgresql://fin:fin@localhost:5432/fin"
DEFAULT_REDIS = "redis://localhost:6379/0"
DEFAULT_MAILHOG = "http://localhost:8025"
DEFAULT_API = "http://localhost:8000"

# Fixed so a crashed run leaves exactly one row to reclaim rather than a new one
# every time. app_user.id has no sequence, which makes choosing it our problem;
# a value this far out cannot collide with a seeded or a real user.
E2E_USER_ID = 900_001
E2E_SYMBOL = "E2E.BTC"
E2E_EXCHANGE = "CRYPTO"

REFERENCE = Decimal("61250.10")
BREACHED = Decimal("57575.09")

# `sustain_seconds: 0` still takes two evaluations, and it is worth being precise
# about why: `decide()` sends OK -> PENDING on the pass that first sees the
# condition met and only tests the sustain window from PENDING. Zero removes the
# wait, not the state. Two scheduler ticks, so about two minutes.
# The account key is filled in by the fixture: `account_id` is required for every
# instrument-scoped rule since Unit 51 and the id is not known until the row is written.
# This tier builds the whole world it asserts against, and the account is now part of it.
E2E_ACCOUNT_NAME = "e2e fixture account"

RULE_SPEC: dict[str, object] = {
    "type": "drawdown_from_ref",
    "ref": "prev_close",
    "threshold_pct": 0.05,
    "sustain_seconds": 0,
    "hysteresis_pct": 0.01,
    "notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1},
}

# The last price has to stay usable across both evaluations, and CRYPTO refuses a
# quote over 30 seconds old. One write would go stale between the two ticks and
# the alert would sit in INSUFFICIENT_DATA forever, so this tier keeps a feed
# running the way the streamer would.
FEED_REFRESH_SECONDS = 5
FEED_TTL_SECONDS = 60


def db_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or DEFAULT_DB


def redis_url() -> str:
    """Database 0, deliberately. See the module docstring."""
    return os.environ.get("TEST_REDIS_URL") or DEFAULT_REDIS


def mailhog_url() -> str:
    return os.environ.get("MAILHOG_URL") or DEFAULT_MAILHOG


def api_url() -> str:
    return os.environ.get("TEST_API_URL") or DEFAULT_API


def api_token() -> str:
    """The token web-api is actually running with, not the one this shell exported.

    The four accessors above are host-reachability overrides: `.env` names `postgres`
    and `redis`, which resolve on the compose network and nowhere else, so reading
    `.env` for those would be wrong. A credential is the opposite case -- `.env` holds
    the value web-api was started with, and it is the only value that will be accepted.

    Reading `os.environ` alone made the acknowledgement half of the trend acceptance
    skip on any shell that had not exported the token, which every shell is, and
    `check_all.py --e2e` reported the row green. Same shape as `scripts`'
    `_host_url`: an explicit override wins, otherwise ask the settings.
    """
    from app.settings import get_settings

    return os.environ.get("INTERNAL_API_TOKEN") or get_settings().internal_api_token


async def mail_to_address(client: httpx.AsyncClient, address: str) -> list[dict]:
    """Every message MailHog holds for one address.

    Scoped by recipient rather than counting the whole inbox: the dev stack's own
    seeded rules deliver mail to the same sink, so a total count would be a count
    of somebody else's alerts as well.

    Here rather than in one test module because two acceptance tests need it, and
    the second one copying it is how two helpers drift into disagreeing about what
    "one mail" means.
    """
    response = await client.get(
        "/api/v2/search", params={"kind": "to", "query": address, "limit": 50}
    )
    response.raise_for_status()
    return response.json()["items"]


@dataclass(frozen=True, slots=True)
class Scenario:
    """The row ids this run created, and the address only it uses."""

    user_id: int
    instrument_id: int
    rule_key: str
    email: str


@pytest_asyncio.fixture
async def db() -> AsyncIterator[psycopg.AsyncConnection]:
    """An autocommit connection. This tier's writes have to be visible to the
    worker, which rules out the contract tier's open transaction."""
    try:
        conn = await psycopg.AsyncConnection.connect(
            db_url(), row_factory=dict_row, autocommit=True, connect_timeout=3
        )
    except psycopg.OperationalError as exc:
        pytest.skip(f"e2e needs Postgres at {db_url()}: {exc}")
    try:
        yield conn
    finally:
        await conn.close()


@pytest_asyncio.fixture
async def redis_client() -> AsyncIterator[Redis]:
    client = Redis.from_url(redis_url(), decode_responses=True, socket_connect_timeout=3)
    try:
        await client.ping()
    except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError) as exc:
        await client.aclose()
        pytest.skip(f"e2e needs Redis at {redis_url()}: {exc}")
    from app.store.lastprice import reset_script_cache

    reset_script_cache()
    try:
        yield client
    finally:
        reset_script_cache()
        await client.aclose()


@pytest_asyncio.fixture
async def mailhog() -> AsyncIterator[httpx.AsyncClient]:
    client = httpx.AsyncClient(base_url=mailhog_url(), timeout=5)
    try:
        await client.get("/api/v2/messages", params={"limit": 1})
    except httpx.HTTPError as exc:
        await client.aclose()
        pytest.skip(f"e2e needs MailHog at {mailhog_url()}: {exc}")
    try:
        yield client
    finally:
        await client.aclose()


@pytest_asyncio.fixture
async def api() -> AsyncIterator[httpx.AsyncClient]:
    """The real `web-api`, with the internal token the middleware requires.

    A write over HTTP is the only way to exercise the ack the way a person does --
    `services/alerts.acknowledge_alert` is covered in the contract tier, and what
    this adds is the route, the token check and the response shape a client reads.
    """
    token = api_token()
    if not token:
        pytest.skip("e2e needs INTERNAL_API_TOKEN, in the environment or in .env")
    client = httpx.AsyncClient(
        base_url=api_url(), timeout=10, headers={"X-Internal-Token": token}
    )
    try:
        response = await client.get("/healthz")
        response.raise_for_status()
    except httpx.HTTPError as exc:
        await client.aclose()
        pytest.skip(f"e2e needs web-api at {api_url()}: {exc}")
    try:
        yield client
    finally:
        await client.aclose()


@pytest_asyncio.fixture
async def worker_running(db: psycopg.AsyncConnection) -> None:
    """Skip unless something is draining the job queue.

    Without this the test would spend its whole deadline waiting and then report
    a failed assertion, which reads as "delivery is broken" when it means "the
    worker is not up". A check that did not run must not print PASS (T5), and it
    must not print FAIL either.
    """
    cur = await db.execute(
        "SELECT count(*) AS n FROM job "
        "WHERE state = 'done' AND created_at > now() - interval '3 minutes'"
    )
    row = await cur.fetchone()
    if not row["n"]:
        pytest.skip(
            "e2e needs the worker container running: no job enqueued in the last "
            "3 minutes has reached 'done' (docker compose -f compose.dev.yml up -d worker)"
        )


@pytest_asyncio.fixture
async def scenario(
    db: psycopg.AsyncConnection, worker_running: None
) -> AsyncIterator[Scenario]:
    """A user, an instrument, a T1 position, a reference close and one rule.

    Everything is upserted rather than inserted, so a run that died before its
    cleanup leaves the next one able to reclaim the same rows instead of failing
    on a unique constraint.
    """
    email = f"e2e-{uuid.uuid4().hex[:12]}@fin-assist.test"
    rule_key = "e2e-drawdown"

    await db.execute(
        """
        INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
        ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
        """,
        (E2E_USER_ID, email),
    )
    cur = await db.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', %s, %s, 'USD', 'e2e fixture')
        ON CONFLICT (exchange, display_symbol) DO UPDATE SET is_active = true
        RETURNING id
        """,
        (E2E_EXCHANGE, E2E_SYMBOL),
    )
    instrument_id = (await cur.fetchone())["id"]

    await db.execute(
        "INSERT INTO watchlist (user_id, instrument_id, tier) VALUES (%s, %s, 'position') "
        "ON CONFLICT (user_id, instrument_id) DO UPDATE SET tier = 'position'",
        (E2E_USER_ID, instrument_id),
    )
    # Same shape migration 016 seeds, and for the same reason: this is the row
    # `fetch_prev_close` will write when ingest_poll exists, so the evaluator's
    # query is already the one the real poller will feed.
    await db.execute(
        """
        INSERT INTO daily_bar (instrument_id, bar_date, adjust_kind,
                               open, high, low, close, src, as_of)
        VALUES (%s, current_date - 1, 'raw', %s, %s, %s, %s, 'e2e', now())
        ON CONFLICT (instrument_id, bar_date, adjust_kind) DO UPDATE SET close = EXCLUDED.close
        """,
        (instrument_id, REFERENCE, REFERENCE, REFERENCE, REFERENCE),
    )
    cur = await db.execute(
        """
        INSERT INTO account (user_id, name, kind, base_currency)
        VALUES (%s, %s, 'brokerage', 'USD')
        ON CONFLICT (user_id, name) DO UPDATE SET is_active = true
        RETURNING id
        """,
        (E2E_USER_ID, E2E_ACCOUNT_NAME),
    )
    account_id = (await cur.fetchone())["id"]
    await db.execute(
        """
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        VALUES (%s, %s, 1, true, %s::jsonb)
        ON CONFLICT (user_id, rule_key, version) DO UPDATE SET spec = EXCLUDED.spec
        """,
        (E2E_USER_ID, rule_key, json.dumps({**RULE_SPEC, "account_id": account_id})),
    )

    try:
        yield Scenario(E2E_USER_ID, instrument_id, rule_key, email)
    finally:
        await _cleanup(db, E2E_USER_ID, instrument_id)


async def _cleanup(db: psycopg.AsyncConnection, user_id: int, instrument_id: int) -> None:
    """Remove only what this tier created, in foreign-key order.

    Every statement is scoped by user or instrument. A bare `DELETE FROM outbox`
    would take a developer's pending mail with it, and it would race the live
    worker inserting into the same tables in the opposite order.

    `alert_event` is append-only by contract everywhere else in the codebase.
    Deleting it is defensible here for the same reason migration 016's downgrade
    gives: these rows are test fixtures about a synthetic instrument, not an
    audit trail anybody will read. The same goes for `agent_run`, which arrived
    in this teardown the day a firing started opening one -- see below.
    """
    await db.execute(
        "DELETE FROM outbox WHERE alert_event_id IN "
        "(SELECT id FROM alert_event WHERE instrument_id = %s)",
        (instrument_id,),
    )
    for table in ("alert_event", "alert_state"):
        await db.execute(
            f"DELETE FROM {table} WHERE instrument_id = %s",  # noqa: S608  fixed names
            (instrument_id,),
        )
    await db.execute("DELETE FROM alert_rule WHERE user_id = %s", (user_id,))
    # After the rule, because the rule is what names it, and before the user for the
    # foreign key. `txn` is not scoped here: this tier writes none.
    await db.execute("DELETE FROM account WHERE user_id = %s", (user_id,))
    await db.execute("DELETE FROM watchlist WHERE user_id = %s", (user_id,))
    for table in ("daily_bar", "minute_bar"):
        await db.execute(
            f"DELETE FROM {table} WHERE instrument_id = %s",  # noqa: S608  fixed names
            (instrument_id,),
        )
    await db.execute("DELETE FROM instrument WHERE id = %s", (instrument_id,))
    # Units 29a and 29b, and the same lesson a second time. `agent_report` is a
    # scheduled daily kind that loops **every** user, so the fixture user acquires
    # `report` rows without this tier doing anything, and `report_narrative`
    # follows behind them. That adds three edges into the deletes below:
    # `report.user_id -> app_user`, `report_narrative.agent_run_id -> agent_run`,
    # and the circular `report.delivered_narrative_id -> report_narrative`, which
    # is why the pointer is cleared before the narratives go.
    #
    # 29a introduced the first of those and did not come here, because contract
    # tests roll back and this is the only tier that deletes a user. The edge is
    # invisible until a teardown meets it -- which is exactly what the note below
    # already says about Unit 28, written before it happened twice.
    #
    # Unit 29d adds a fourth thing to reach, and it is not a foreign key: a report
    # mail carries `alert_event_id IS NULL`, so the `DELETE FROM outbox` above --
    # which scopes itself through `alert_event` -- cannot see it. Left behind, it
    # is a `pending` row a later run's `send_outbox` would claim and try to
    # deliver, which is worse than an orphan: an orphan fails a foreign key and
    # says so, and this one succeeds.
    await db.execute(
        "DELETE FROM outbox WHERE alert_event_id IS NULL AND (payload->>'report_id')::bigint "
        "IN (SELECT id FROM report WHERE user_id = %s)",
        (user_id,),
    )
    await db.execute(
        "UPDATE report SET delivered_narrative_id = NULL WHERE user_id = %s",
        (user_id,),
    )
    await db.execute(
        "DELETE FROM report_narrative WHERE report_id IN "
        "(SELECT id FROM report WHERE user_id = %s)",
        (user_id,),
    )
    await db.execute("DELETE FROM report WHERE user_id = %s", (user_id,))
    # Unit 28. `enrich_alert_narrative` opens an `agent_run` owned by the alert's
    # user, so a firing now leaves a row referencing the fixture user and the
    # final DELETE fails on the foreign key. Caught by this tier and by nothing
    # else: no contract test deletes a user, so the edge was invisible until a
    # teardown met it.
    await db.execute(
        "DELETE FROM agent_tool_call WHERE agent_run_id IN "
        "(SELECT id FROM agent_run WHERE user_id = %s)",
        (user_id,),
    )
    await db.execute("DELETE FROM agent_run WHERE user_id = %s", (user_id,))
    # Unit 30a, and the fourth gate in a row to add an edge here. The worker writes
    # five `user_preference` rows for **every** user in `all_ids` at every boot, so
    # this tier's user acquires them without the tier doing anything -- exactly the
    # shape `report` had in 29a. Invisible to `check_all.py` without `--e2e`.
    #
    # `conversation` is deliberately **not** deleted beside it. Nothing loops users
    # to open one, so this tier's user never acquires a row, and the docstring above
    # says this teardown removes only what the tier created. Named so the next person
    # meeting this list does not have to re-derive why one edge is here and one is not.
    await db.execute("DELETE FROM user_preference WHERE user_id = %s", (user_id,))
    await db.execute("DELETE FROM app_user WHERE id = %s", (user_id,))


class PriceFeed:
    """What the streamer would be doing, reduced to the one key that matters.

    The real streamer is not used: it would need an `instrument_alias` row, a
    replay fixture and a container restart, and it would add nothing -- ticks
    carry no trace of their own, so the chain this tier asserts starts at the
    evaluation job regardless.
    """

    def __init__(self, client: Redis, instrument_id: int) -> None:
        self._client = client
        self._instrument_id = instrument_id
        self._price: Decimal | None = None
        self._task: asyncio.Task[None] | None = None

    def set(self, price: Decimal) -> None:
        self._price = price

    async def _run(self) -> None:
        while True:
            if self._price is not None:
                await lastprice.put(
                    self._client,
                    Tick(
                        instrument_id=self._instrument_id,
                        price=self._price,
                        as_of=datetime.now(UTC),
                        src="e2e",
                    ),
                    FEED_TTL_SECONDS,
                )
            await asyncio.sleep(FEED_REFRESH_SECONDS)

    async def __aenter__(self) -> PriceFeed:
        self._task = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, *_exc: object) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self._client.delete(f"lp:{self._instrument_id}")


@pytest_asyncio.fixture
async def price_feed(redis_client: Redis, scenario: Scenario) -> AsyncIterator[PriceFeed]:
    async with PriceFeed(redis_client, scenario.instrument_id) as feed:
        yield feed
