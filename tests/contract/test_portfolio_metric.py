"""`portfolio_metric` against a real Postgres, and the prerequisite chain.

Two things here need a database rather than a mock.

The **round trip** does, because the interesting part is what the columns can and
cannot hold. Migration 011 gave the table a nullable `value` and no room for a
reason, so a NULL row could not say which of four absences it was; 022 added the
column, and the claim worth pinning is that a stored refusal comes back naming
itself. A mock would happily return whatever the writer passed in.

The **prerequisite chain** does, because `is_kind_done` is a query. It filters on
`job.trading_day`, so the whole mechanism rests on two kinds computing that day
identically -- and the failure mode is not an exception, it is a handler that waits
out its attempts and dies every day while the log says only "waiting". That is
worth catching in a test rather than in production.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest

from app.domain.risk_model import Metric
from app.store import jobs as job_store
from app.store import portfolio_metric as metric_store

TRACEPARENT = "00-" + "c" * 32 + "-" + "d" * 16 + "-01"

USER_ID = 1

# Deliberately beyond any date the real jobs will ever write. The developer
# database holds genuine `portfolio_metric` rows from the nightly chain and from
# the e2e acceptance, and two of the tests below are about which of two rows is
# *newest* -- so a real row dated after the test's own would fail them, which is
# exactly what happened the first time this file was run on a machine that had run
# the job. Deleting the real rows instead would make the next manual check of the
# demo silently wrong; moving out of their way costs nothing.
DAY = date(2099, 8, 18)
EARLIER = date(2099, 8, 17)
COMPUTED_AT = datetime(2099, 8, 19, 0, 5, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def empty_metrics(conn: psycopg.AsyncConnection):
    """Start from no rows in this file's own date window.

    Scoped rather than truncating the table: a developer's database holds real rows
    from the nightly job, and a test that deleted them would make the next manual
    check of the demo silently wrong. The window is in 2099 -- see the note on
    `DAY` -- so this deletes only rows a previous run of this file left behind.
    """
    await conn.execute(
        "DELETE FROM portfolio_metric WHERE user_id = %s AND metric_date >= %s",
        (USER_ID, EARLIER),
    )


def valued(metric: str = "top1_weight", value: str = "0.31") -> Metric:
    return Metric(
        metric=metric,
        value=Decimal(value),
        unavailable_kind=None,
        n_obs=250,
        n_holdings=9,
        window_days=365,
    )


def refused(metric: str, kind: str, *, n_obs: int | None = None) -> Metric:
    return Metric(
        metric=metric,
        value=None,
        unavailable_kind=kind,
        n_obs=n_obs,
        n_holdings=9,
        window_days=365,
    )


# -- the round trip -----------------------------------------------------------


async def test_a_value_survives_the_ratio_domain(conn: psycopg.AsyncConnection) -> None:
    """`value` is the `ratio` DOMAIN, `numeric(12,8)`.

    `risk_model` quantizes to `RATIO_PLACES = 8` precisely so a figure a model
    reads and a figure a row holds are the same number rather than two roundings
    of one estimate. Asserted against the database because that is the half of the
    claim Python cannot make on its own.
    """
    written = await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=DAY,
        metrics=[valued(value="0.31415926")],
        computed_at=COMPUTED_AT,
    )
    assert written == 1

    stored = (await metric_store.on_date(conn, USER_ID, DAY))["top1_weight"]
    assert stored.value == Decimal("0.31415926")
    assert stored.unavailable_reason is None
    assert stored.n_obs == 250
    assert stored.n_holdings == 9
    assert stored.window_days == 365


async def test_a_refusal_comes_back_naming_itself(conn: psycopg.AsyncConnection) -> None:
    """The whole reason migration 022 exists.

    Four reasons with different fixes, and before that column all four were one
    NULL. `insufficient_history` says wait for the backfill; `weights_withheld`
    says a holding could not be priced and somebody should look at the feed;
    `no_benchmark` says no amount of waiting produces one. Asserted as a set,
    because the failure this guards against is not one wrong reason -- it is every
    reason collapsing into the same absence.
    """
    await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=DAY,
        metrics=[
            refused("avg_pairwise_corr", "insufficient_history", n_obs=41),
            refused("hhi", "weights_withheld"),
            refused("beta_vs_benchmark", "no_benchmark"),
        ],
        computed_at=COMPUTED_AT,
    )

    stored = await metric_store.on_date(conn, USER_ID, DAY)
    assert {m: s.unavailable_reason for m, s in stored.items()} == {
        "avg_pairwise_corr": "insufficient_history",
        "hhi": "weights_withheld",
        "beta_vs_benchmark": "no_benchmark",
    }
    # And the count that makes one of them actionable survives too: 41 observations
    # says how much longer to wait, where a bare reason does not.
    assert stored["avg_pairwise_corr"].n_obs == 41


async def test_a_missing_metric_is_absent_rather_than_null(
    conn: psycopg.AsyncConnection,
) -> None:
    """Two absences, and the read must not merge them.

    A metric with no row means `compute_portfolio_metric` never ran for that day --
    go and look at the queue. A row with a NULL value means it ran and declined --
    the reason says what to do. `on_date` therefore omits the key rather than
    returning a row of nulls, because an absent row and a row saying "absent" are
    different claims and only the second is evidence the job ran.
    """
    await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=DAY,
        metrics=[refused("hhi", "weights_withheld")],
        computed_at=COMPUTED_AT,
    )
    stored = await metric_store.on_date(conn, USER_ID, DAY)
    assert "hhi" in stored
    assert stored["hhi"].value is None
    assert "top1_weight" not in stored
    assert stored.get("top1_weight") is None


async def test_recomputing_a_day_replaces_the_refusal_with_the_number(
    conn: psycopg.AsyncConnection,
) -> None:
    """The upsert is what makes the handler retryable, and retrying is wanted.

    At-least-once delivery is a project invariant, so a handler that could not be
    run twice would be a handler that cannot be retried. More than that: a day
    first computed while an FX rate was missing stored `weights_withheld`, and the
    same day recomputed after the rate arrives should store the number. If the
    write were insert-only, the fix would never take effect.
    """
    await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=DAY,
        metrics=[refused("top1_weight", "weights_withheld")],
        computed_at=COMPUTED_AT,
    )
    await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=DAY,
        metrics=[valued()],
        computed_at=COMPUTED_AT,
    )

    stored = await metric_store.on_date(conn, USER_ID, DAY)
    assert stored["top1_weight"].value == Decimal("0.31")
    assert stored["top1_weight"].unavailable_reason is None
    # One row, not two: the day is part of the primary key.
    cur = await conn.execute(
        "SELECT count(*) AS n FROM portfolio_metric WHERE user_id=%s AND metric_date=%s",
        (USER_ID, DAY),
    )
    assert (await cur.fetchone())["n"] == 1


async def test_latest_reads_across_days_and_the_evaluator_must_not_use_it(
    conn: psycopg.AsyncConnection,
) -> None:
    """`latest` answers "the best figure there is", which is the wrong question here.

    The evaluator reads the day it is evaluating. A threshold crossed last Tuesday
    and not since is not a threshold crossed today, so reading the newest row would
    make a stalled `compute_portfolio_metric` look like a steady signal. The same
    split `latest_daily` grew a `src` parameter for.

    Asserted by showing the two reads disagree, which is the only way to make the
    distinction visible: `on_date` for a day with no row answers nothing, while
    `latest` cheerfully answers with another day's number.
    """
    await metric_store.upsert_metrics(
        conn,
        user_id=USER_ID,
        metric_date=EARLIER,
        metrics=[valued(value="0.29")],
        computed_at=COMPUTED_AT,
    )

    assert "top1_weight" not in await metric_store.on_date(conn, USER_ID, DAY)
    newest = await metric_store.latest(conn, USER_ID, "top1_weight")
    assert newest is not None
    assert newest.metric_date == EARLIER


async def test_a_row_written_before_the_reason_column_is_still_readable(
    conn: psycopg.AsyncConnection,
) -> None:
    """Migration 022's backfill, and the reason it is not optional.

    Adding a nullable column leaves a pre-existing NULL-`value` row with a NULL
    reason -- and that is the one pair `StoredMetric` refuses to construct, so the
    row stops being uninformative and becomes *unreadable*: `on_date` raises
    instead of answering.

    Nothing produces such a row on a fresh deployment, because the table had no
    writer before Unit 27. What produces one is a downgrade past 022 followed by an
    upgrade, which is how this was found -- the two `no_benchmark` rows on a
    developer database came back with their reason dropped.

    Simulated here by writing the row the way the pre-022 world could, then reading
    it. `reason_not_recorded` is deliberately not one of
    `METRIC_UNAVAILABLE_KINDS`: it says something about this table's history rather
    than about the data, and re-running the job replaces it with the truth.
    """
    await conn.execute(
        """
        INSERT INTO portfolio_metric (user_id, metric_date, metric, value, computed_at)
        VALUES (%s, %s, 'beta_vs_benchmark', NULL, %s)
        """,
        (USER_ID, DAY, COMPUTED_AT),
    )
    # The state the migration exists to prevent, reachable only by writing around
    # the store module -- which is what a pre-022 writer effectively was.
    with pytest.raises(ValueError, match="exactly one of value and unavailable_reason"):
        await metric_store.on_date(conn, USER_ID, DAY)

    await conn.execute(
        """
        UPDATE portfolio_metric SET unavailable_reason = 'reason_not_recorded'
        WHERE value IS NULL AND unavailable_reason IS NULL
        """
    )
    stored = await metric_store.on_date(conn, USER_ID, DAY)
    assert stored["beta_vs_benchmark"].unavailable_reason == "reason_not_recorded"


# -- the prerequisite chain ---------------------------------------------------


async def test_a_prerequisite_is_only_done_for_the_day_it_ran_for(
    conn: psycopg.AsyncConnection,
) -> None:
    """`is_kind_done` filters on `trading_day`, and that is the load-bearing part.

    A kind that stamped the day even slightly differently from the kind depending
    on it would never see its prerequisite as done. There is no exception and no
    error log worth reading -- just a job that waits out its five attempts and dies,
    every single day, which is why the day rule is one function
    (`ingest_poll.settled_utc_day`) shared by every link in the chain.
    """
    await conn.execute("DELETE FROM job WHERE kind = 'daily_bars'")

    assert await job_store.is_kind_done(conn, "daily_bars", DAY) is False

    job_id = await job_store.enqueue(
        conn, "daily_bars", {}, TRACEPARENT, idempotency_key="t-1", trading_day=DAY
    )
    assert job_id is not None
    # Queued is not done. The prerequisite is about completion, not about existence.
    assert await job_store.is_kind_done(conn, "daily_bars", DAY) is False

    await conn.execute("UPDATE job SET state = 'done' WHERE id = %s", (job_id,))
    assert await job_store.is_kind_done(conn, "daily_bars", DAY) is True
    # The neighbouring day is untouched, which is the filter doing its job.
    assert await job_store.is_kind_done(conn, "daily_bars", EARLIER) is False


async def test_a_kind_with_no_trading_day_can_never_be_a_prerequisite(
    conn: psycopg.AsyncConnection,
) -> None:
    """The structural reason the scheduler stamps the column at all.

    A NULL `trading_day` can never equal the day a dependent asks about, so a kind
    that leaves it NULL is undependable-on by construction -- which is exactly why
    `Periodic.trading_day` exists and why the two new daily kinds set it.
    """
    await conn.execute("DELETE FROM job WHERE kind = 'daily_bars'")
    job_id = await job_store.enqueue(
        conn, "daily_bars", {}, TRACEPARENT, idempotency_key="t-2"
    )
    await conn.execute("UPDATE job SET state = 'done' WHERE id = %s", (job_id,))
    assert await job_store.is_kind_done(conn, "daily_bars", DAY) is False
