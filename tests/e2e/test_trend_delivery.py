"""The trend-alert acceptance, in the two halves a daily cadence forces apart.

`test_alert_delivery.py` can refuse to enqueue anything, because a minute bucket
arrives inside the test's own lifetime -- so waiting for the worker's scheduler is
both honest and affordable, and the scheduler deciding to run is one of the seams
being tested.

A daily bucket does not arrive inside a three-minute test, and waiting until
tomorrow is not a test. So the seam splits, and both halves are owed:

  1. **the wiring** -- the scheduler enqueues both new kinds, and stamps them with a
     `trading_day`, which is what makes one dependable on the other at all. Cheap,
     and it fails for a different reason than the second half.
  2. **the chain** -- the two handlers driven directly: metrics land, the seeded
     rule reaches FIRING, exactly one mail arrives at MailHog, one trace id links
     the transition to the mail, and the ack moves it to ACKED.

Saying which half is which matters. Driving a handler by hand is exactly what the
minute acceptance refuses to do, and the reason it can refuse does not apply here.
What is *not* being claimed by half 2 is that the worker would have run these at the
right time -- that is half 1's job, and neither alone is the acceptance.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, date, datetime, timedelta

import httpx
import psycopg
import pytest
import pytest_asyncio

from app.domain.alert_engine import State
from app.services import ingest_poll
from app.services.jobs import handlers  # noqa: F401  importing registers them
from app.services.jobs.registry import EmptyPayload, JobMeta, lookup
from app.store import jobs as job_store
from app.tracing import new_traceparent, trace_id_of

from .conftest import mail_to_address, redis_url

pytestmark = [pytest.mark.asyncio, pytest.mark.slow, pytest.mark.e2e]

# The rule migration 023 seeds, and the metric it is about.
RULE_KEY = "portfolio-concentration-dev"
METRIC = "top1_weight"

MAIL_DEADLINE = timedelta(minutes=2)
POLL_INTERVAL = 2.0


@pytest_asyncio.fixture
async def app_redis(monkeypatch: pytest.MonkeyPatch):
    """Open the module-level Redis client the handlers reach for.

    The handlers call `store.redis.get_client()` rather than taking a client,
    because in the worker the lifecycle belongs to the process. Driving one from a
    test means standing that lifecycle up -- a real cost of testing a handler
    directly rather than through the queue, and worth seeing rather than hiding
    behind a patch.

    `REDIS_URL` has to be redirected first. Inside compose it is `redis:6379`,
    which does not resolve from the host -- the reason `conftest` reads
    `TEST_REDIS_URL` instead and says so. `get_settings` is `lru_cache`d, so the
    cache is cleared on the way in and on the way out; leaving a test's URL in it
    would leak into every later test in the session.

    Deliberately not the `redis_client` fixture: that one is a second client for
    the test's own reads, and sharing it would let a test's `aclose` shut a client
    a handler is still using.
    """
    from app.settings import get_settings
    from app.store.redis import close_client, open_client

    monkeypatch.setenv("REDIS_URL", redis_url())
    get_settings.cache_clear()
    try:
        await open_client()
    except Exception as exc:  # noqa: BLE001  any connection failure is a skip
        pytest.skip(f"e2e needs Redis for the metric handler: {exc}")
    try:
        yield
    finally:
        await close_client()
        get_settings.cache_clear()


async def mark_done(db: psycopg.AsyncConnection, kind: str, day: date) -> None:
    """Make `kind` look complete for `day`, so a dependent can proceed.

    The prerequisite check is what half 1 covers; here it is a precondition rather
    than the subject, and satisfying it explicitly is more honest than reaching for
    a day on which the real poller happens to have run.
    """
    if await job_store.is_kind_done(db, kind, day):
        return
    job_id = await job_store.enqueue(
        db, kind, {}, new_traceparent(), idempotency_key=f"e2e-{kind}-{day}", trading_day=day
    )
    await db.execute("UPDATE job SET state = 'done' WHERE id = %s", (job_id,))
    await db.commit()


async def run_handler(db: psycopg.AsyncConnection, kind: str, day: date, traceparent: str) -> None:
    meta = JobMeta(id=0, kind=kind, traceparent=traceparent, attempts=0, trading_day=day)
    await lookup(kind).handler(db, EmptyPayload(), meta)
    await db.commit()


# -- half 1: the wiring ------------------------------------------------------


async def test_the_scheduler_enqueues_both_daily_kinds_with_a_trading_day(
    db: psycopg.AsyncConnection, worker_running: None
):
    """The half that says the worker would have run these, and stamped them.

    `store/jobs.is_kind_done` filters on `job.trading_day`, so a kind that leaves
    it NULL is undependable-on by construction. The failure this catches is silent:
    the dependent job waits out its attempts and dies every day, with nothing in
    the log but "waiting on a prerequisite".

    A day of window rather than three minutes, because these are daily kinds: a
    three-minute window would report a correctly-scheduled system as broken for
    every minute of the day except the one after midnight UTC.
    """
    since = datetime.now(UTC) - timedelta(days=1)
    cur = await db.execute(
        "SELECT kind, count(*) AS n, count(trading_day) AS stamped FROM job "
        "WHERE created_at > %s GROUP BY kind",
        (since,),
    )
    seen = {row["kind"]: (row["n"], row["stamped"]) for row in await cur.fetchall()}

    for kind in ("compute_portfolio_metric", "evaluate_trend_alerts"):
        assert kind in seen, f"the scheduler enqueued no {kind} in 24h: {sorted(seen)}"
        count, stamped = seen[kind]
        assert stamped == count, (
            f"{kind}: {count - stamped} of {count} rows carry no trading_day, so "
            "is_kind_done can never match them"
        )


async def test_the_chain_shares_one_trading_day_rule(db: psycopg.AsyncConnection):
    """The two links must agree on the day, or the prerequisite is never found.

    Asserted against the rows the scheduler actually wrote rather than against the
    functions, which `tests/unit/test_scheduler_buckets.py` already pins. What this
    adds is that the running worker agrees -- a stale container serving an older
    `settled_utc_day` would show up here and nowhere else.
    """
    since = datetime.now(UTC) - timedelta(hours=26)
    cur = await db.execute(
        "SELECT kind, array_agg(DISTINCT trading_day) AS days FROM job "
        "WHERE created_at > %s AND kind IN "
        "('daily_bars', 'compute_portfolio_metric', 'evaluate_trend_alerts') "
        "GROUP BY kind",
        (since,),
    )
    rows = {r["kind"]: set(r["days"]) for r in await cur.fetchall()}
    if len(rows) < 3:
        pytest.skip(f"not every daily kind has run in 26h: {sorted(rows)}")
    # The sets need not be equal -- a 26-hour window can straddle a rollover -- but
    # they must overlap, or no dependent could ever see its prerequisite done.
    common = set.intersection(*rows.values())
    assert common, f"the daily kinds share no trading_day: {rows}"


# -- half 2: the chain -------------------------------------------------------


async def test_the_seeded_trend_rule_fires_once_and_can_be_acknowledged(
    db: psycopg.AsyncConnection,
    mailhog: httpx.AsyncClient,
    api: httpx.AsyncClient,
    app_redis: None,
):
    """Metrics land, the rule fires, exactly one mail arrives, the ack answers it.

    Four claims in one test on purpose: they are one causal chain, and splitting
    them would mean driving the chain four times for a result that only means
    anything in order.

    **Two evaluations, not one.** `OK -> PENDING` and `PENDING -> FIRING` are
    separate transitions whatever `sustain_seconds` says, so a rule with no sustain
    window still needs a second reading. The seeded rule has none, which makes this
    the shortest the chain can be rather than a shortcut through it.
    """
    day = ingest_poll.settled_utc_day(datetime.now(UTC))

    cur = await db.execute(
        "SELECT r.id, u.email FROM alert_rule r JOIN app_user u ON u.id = r.user_id "
        "WHERE r.rule_key = %s AND r.is_current",
        (RULE_KEY,),
    )
    rule = await cur.fetchone()
    assert rule is not None, f"migration 023 should have seeded {RULE_KEY!r}"

    # Start from no state for this rule, so the two transitions below are this
    # test's own rather than yesterday's.
    await db.execute(
        "DELETE FROM outbox WHERE alert_event_id IN "
        "(SELECT id FROM alert_event WHERE alert_rule_id = %s)",
        (rule["id"],),
    )
    await db.execute("DELETE FROM alert_event WHERE alert_rule_id = %s", (rule["id"],))
    await db.execute("DELETE FROM alert_state WHERE alert_rule_id = %s", (rule["id"],))
    await db.commit()

    await mark_done(db, "daily_bars", day)
    traceparent = new_traceparent()
    await run_handler(db, "compute_portfolio_metric", day, traceparent)

    cur = await db.execute(
        "SELECT metric, value, unavailable_reason FROM portfolio_metric "
        "WHERE user_id = 1 AND metric_date = %s",
        (day,),
    )
    metrics = {r["metric"]: r for r in await cur.fetchall()}
    assert metrics, "compute_portfolio_metric wrote nothing"
    # Every row has a value or a reason, never both and never neither. The
    # invariant migration 022 exists for, checked where the rows really are.
    for row in metrics.values():
        assert (row["value"] is None) != (row["unavailable_reason"] is None), row
    if metrics[METRIC]["value"] is None:
        pytest.skip(
            f"{METRIC} is unavailable ({metrics[METRIC]['unavailable_reason']}): the "
            "demo portfolio needs every holding priced, which needs the equity "
            "backfill and an EUR rate. That is the tripwire, not a failure"
        )

    await mark_done(db, "compute_portfolio_metric", day)
    for _ in range(2):
        await run_handler(db, "evaluate_trend_alerts", day, traceparent)

    cur = await db.execute(
        "SELECT state, fire_count_today, last_notified_metric FROM alert_state "
        "WHERE alert_rule_id = %s AND instrument_id IS NULL",
        (rule["id"],),
    )
    state = await cur.fetchone()
    assert state is not None, "no portfolio-scoped state row was written"
    assert state["state"] == State.FIRING.value
    assert state["fire_count_today"] == 1

    # Exactly one mail, and it is a metric rather than a drawdown. The subject
    # matters: it is the only thing that reaches a phone's notification shade, and
    # reusing the drawdown renderer would have said "N% below its reference" about
    # a concentration that rose.
    #
    # Counted as *new* message ids rather than as a total, and the difference is not
    # pedantry -- it is the difference between this asserting anything and not.
    # `test_alert_delivery.py` can count a total because its scenario invents an
    # email address per run; this one mails the seeded demo user, whose address is
    # shared with every previous run and with the manual runbook. The first draft
    # counted totals and passed in half a second off a mail from an hour earlier,
    # having driven the whole chain and checked none of it.
    trace = trace_id_of(traceparent)
    before = {m["ID"] for m in await mail_to_address(mailhog, rule["email"])}
    limit = time.monotonic() + MAIL_DEADLINE.total_seconds()
    fresh: list[dict] = []
    while time.monotonic() < limit:
        fresh = [
            m
            for m in await mail_to_address(mailhog, rule["email"])
            if m["ID"] not in before
        ]
        if fresh:
            break
        await asyncio.sleep(POLL_INTERVAL)

    assert len(fresh) == 1, f"expected exactly one new mail, got {len(fresh)}"
    subject = fresh[0]["Content"]["Headers"].get("Subject", [""])[0]
    assert "threshold" in subject, subject
    assert "below its reference" not in subject, (
        f"the trend mail is using the drawdown renderer: {subject}"
    )
    # The metric's own unit reaches the subject line. `top1_weight` is a share, so
    # it reads as a percentage; `hhi` in the same slot must not.
    assert "%" in subject, subject

    # One trace id links the transition and the mail. The metric job ran under the
    # same traceparent, so this is the whole chain the acceptance cares about.
    cur = await db.execute(
        "SELECT count(*) AS n FROM alert_event WHERE alert_rule_id = %s AND trace_id = %s",
        (rule["id"], trace),
    )
    assert (await cur.fetchone())["n"] == 2, "both transitions should carry the trace"

    # And the ack answers it, over HTTP, on its own route.
    response = await api.post(f"/v1/alerts/{RULE_KEY}/portfolio/ack")
    response.raise_for_status()
    assert response.json()["outcome"] == "acknowledged"
    assert response.json()["alert"]["state"] == State.ACKED.value

    # Idempotent: pressing twice produces one acknowledgement, not two.
    again = await api.post(f"/v1/alerts/{RULE_KEY}/portfolio/ack")
    assert again.json()["outcome"] == "already_acknowledged"
    cur = await db.execute(
        "SELECT count(*) AS n FROM alert_event WHERE alert_rule_id = %s AND to_state = 'ACKED'",
        (rule["id"],),
    )
    assert (await cur.fetchone())["n"] == 1
