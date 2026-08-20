"""compute_portfolio_metric -- the daily portfolio risk block, persisted.

Block 01 section 7 and Block 07 section 1.2. Once a day, per user, zero external
calls: everything comes from `daily_bar` and `fx_rate` rows another job already
fetched.

## Why this persists a figure that can be recomputed

`services/portfolio.get_risk_metrics` already answers this question on demand, and
`/v1/pnl` and the `get_risk_metrics` tool both call it. So the rows here are not
a cache -- they are a **history**. A `metric_threshold` rule asks "has correlation
been above 0.75 for three days", and three days ago's value is not recoverable from
today's `daily_bar` window without re-running the whole fold at every past date.
One row a day makes the sustain window a lookup.

That is also why the writer and its reader land together: a table of derived
numbers nothing consults is worse than an absent one, because the rows look like
evidence. `evaluate_trend_alerts` is the reader, in this same unit.

## One window, not the doc's three

Block 07 section 1.2 gives each metric its own window -- 60 trading days for
correlation, 250 for VaR, same-day for the concentration pair. What is stored is
the window `get_risk_metrics` actually computed on, which is one window for all of
them: `RISK_WINDOW_DAYS = 365` calendar days, chosen because a trading-day count is
a per-exchange fact and this portfolio holds both a 24-hour pair and a US equity.
`window_days` on the row is therefore the honest figure rather than the designed
one, and section 1.2 is amended rather than approximated. It matters for reading a
threshold: a correlation over ~250 sessions is a smoother estimate than one over
60, so a threshold cannot be carried over from the design doc unexamined.

## No `daily_risk_model` in front of it

The design's chain is `daily_bars -> daily_risk_model -> compute_portfolio_metric`,
where the middle job persists `vol_estimate` rows. It is not here, and the
dependency is on `daily_bars` directly: `get_risk_metrics` computes its volatility
from `daily_bar` on the fly, so a `vol_estimate` writer would have no reader in
this unit. Report cold-start (Block 07 section 2.5) is what backfills that table,
and it can own it.
"""

from __future__ import annotations

from datetime import UTC, datetime

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import portfolio
from app.services.jobs.registry import EmptyPayload, JobMeta, PrerequisiteNotReady, register
from app.store import jobs as job_store
from app.store import portfolio_metric as metric_store
from app.store import users
from app.store.redis import get_client

log = get_logger(__name__)

# What has to have finished first. `daily_bar` rows are the entire input, so
# running before the poller means computing a window whose last day is missing --
# which does not fail, it silently produces a slightly different number, and that
# is the worst of the three possible outcomes.
REQUIRES = "daily_bars"


@register("compute_portfolio_metric", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    if meta.trading_day is None:
        # A scheduling error rather than a data one: the kind is registered in
        # `SCHEDULE` with a `trading_day` function, so a NULL here means somebody
        # enqueued it by hand. Refusing loudly beats picking a day, because the day
        # is what the row is keyed on and a wrong one is indistinguishable later.
        raise ValueError(
            "compute_portfolio_metric needs a trading_day: the row it writes is "
            "keyed on it and the prerequisite is looked up by it"
        )

    if not await job_store.is_kind_done(conn, REQUIRES, meta.trading_day):
        raise PrerequisiteNotReady(
            f"{REQUIRES} has not completed for {meta.trading_day.isoformat()}"
        )

    client = get_client()
    computed_at = datetime.now(UTC)
    written = 0
    unavailable = 0

    for user_id in await users.all_ids(conn):
        # `account_id=None` is the whole portfolio, and it is not a default being
        # taken lightly: `portfolio_metric`'s primary key is
        # (user_id, metric_date, metric), so a per-account row has nowhere to go.
        # A per-account trend alert would need a column before it needed a job.
        result = await portfolio.get_risk_metrics(
            conn, client, user_id=user_id, account_id=None, as_of=meta.trading_day
        )
        written += await metric_store.upsert_metrics(
            conn,
            user_id=user_id,
            metric_date=result.as_of,
            metrics=result.metrics,
            computed_at=computed_at,
        )
        unavailable += sum(1 for m in result.metrics if m.value is None)

    log.info(
        "portfolio metrics computed",
        extra={
            "job_id": meta.id,
            "trading_day": meta.trading_day.isoformat(),
            "metrics_written": written,
            # Counted and logged rather than left to a reader of the table. A run
            # where every metric came back unavailable is a run worth noticing, and
            # it is not an error: `weights_withheld` on every row is the correct
            # answer to a portfolio with one unpriced holding.
            "metrics_unavailable": unavailable,
        },
    )
