"""`portfolio_metric` access. The table has existed since migration 011 with no
reader and no writer at all; Unit 27 gives it both in one change.

Written together on purpose. A writer with no reader is the shape this project has
now named three times -- `previous_trading_day`, `numeric_verify` before Unit 6c,
`get_bars` -- and a table of derived numbers nothing consults is the worst version
of it, because the rows look like evidence.

## Two absences, and the reason they are not one

A metric can be missing from this table in two different ways, and a caller must
not merge them:

  * **no row for that (user, date, metric)** -- `compute_portfolio_metric` did not
    run. The scheduler is stateless and nothing replays a backlog, so a day whose
    chain never completed simply has no rows. The fix is to look at the queue.
  * **a row whose `value` is NULL**, carrying `unavailable_reason` -- the job ran
    and declined. The fix depends on which reason, which is why migration 022
    added the column: `insufficient_history` means wait, `weights_withheld` means
    a price feed is short, `no_benchmark` means no amount of waiting helps.

Both freeze the alert state machine and neither is zero. `on_date` therefore
returns a mapping that simply lacks the key in the first case, rather than a row
with everything null -- an absent row and a row saying "absent" are different
claims and only one of them is evidence that the job ran.

## The invariant this module carries across the boundary

`domain/risk_model.Metric.__post_init__` refuses a metric with both a value and a
reason, or with neither. The table carries no CHECK to that effect -- deliberately,
per migration 022 -- so this module is where the guarantee is preserved on the way
in, and `_row` is where it is re-asserted on the way out. A row that violates it
was written by something other than this function.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from psycopg import AsyncConnection

from app.domain.risk_model import Metric


@dataclass(frozen=True, slots=True)
class StoredMetric:
    """One `portfolio_metric` row, as a reader needs it.

    Not `risk_model.Metric`, though it holds the same fields plus two: the date the
    metric is *about* and the instant it was computed. Those two are the whole
    reason the table exists rather than the figure being recomputed on demand, so a
    read type that dropped them would make the row indistinguishable from a fresh
    calculation.
    """

    metric: str
    metric_date: date
    value: Decimal | None
    unavailable_reason: str | None
    n_obs: int | None
    n_holdings: int | None
    window_days: int | None
    computed_at: datetime

    def __post_init__(self) -> None:
        if (self.value is None) == (self.unavailable_reason is None):
            raise ValueError(
                f"{self.metric} on {self.metric_date}: exactly one of value and "
                f"unavailable_reason must be set, got value={self.value!r} "
                f"reason={self.unavailable_reason!r}"
            )


_UPSERT = """
INSERT INTO portfolio_metric
       (user_id, metric_date, metric, value, window_days, n_obs, n_holdings,
        unavailable_reason, computed_at)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (user_id, metric_date, metric) DO UPDATE SET
    value              = EXCLUDED.value,
    window_days        = EXCLUDED.window_days,
    n_obs              = EXCLUDED.n_obs,
    n_holdings         = EXCLUDED.n_holdings,
    unavailable_reason = EXCLUDED.unavailable_reason,
    computed_at        = EXCLUDED.computed_at
"""


async def upsert_metrics(
    conn: AsyncConnection,
    *,
    user_id: int,
    metric_date: date,
    metrics: Sequence[Metric],
    computed_at: datetime,
) -> int:
    """Write one row per metric, replacing anything stored for the same day.

    The overwrite is what makes the job idempotent, and re-running it is not merely
    harmless but wanted: a day first computed while a price feed was short stored
    `weights_withheld`, and the same day recomputed after a backfill should store
    the number. At-least-once delivery is a project invariant, so a handler that
    could not be run twice would be a handler that cannot be retried.

    A metric carrying a reason is written as a row, not skipped. Skipping it would
    turn "the job ran and declined, here is why" into "the job did not run", which
    is the distinction this module's docstring exists for.
    """
    if not metrics:
        return 0
    await conn.cursor().executemany(
        _UPSERT,
        [
            (
                user_id,
                metric_date,
                m.metric,
                m.value,
                m.window_days,
                m.n_obs,
                m.n_holdings,
                m.unavailable_kind,
                computed_at,
            )
            for m in metrics
        ],
    )
    return len(metrics)


async def on_date(
    conn: AsyncConnection, user_id: int, metric_date: date
) -> Mapping[str, StoredMetric]:
    """Every metric stored for one day, keyed by metric name.

    A metric with no row is **absent from the mapping**. The caller asking
    `metrics.get(name)` and getting None learns that the computation never ran,
    which is a different thing from a row whose value is NULL -- see the module
    docstring. Returning a dict of every known metric name with nulls filled in
    would erase exactly that difference.
    """
    cur = await conn.execute(
        """
        SELECT metric, metric_date, value, unavailable_reason, n_obs, n_holdings,
               window_days, computed_at
        FROM portfolio_metric
        WHERE user_id = %s AND metric_date = %s
        """,
        (user_id, metric_date),
    )
    return {row["metric"]: StoredMetric(**row) for row in await cur.fetchall()}


async def on_or_before(
    conn: AsyncConnection, user_id: int, day: date
) -> Mapping[str, StoredMetric]:
    """The newest stored row per metric dated at or before `day`, keyed by metric.

    The read a **report** wants, and neither of its two neighbours will do.

    `on_date` asks for one exact day, which is right for an evaluator and wrong
    here: a reporting period ends on a Gregorian bound, so a monthly report's last
    day lands on a weekend roughly two months in seven, and `compute_portfolio_metric`
    writes nothing for a day the market did not settle. An exact read would make
    most monthly reports carry no risk section at all -- and it would report that
    absence as `metric_not_computed`, sending somebody to look at a job queue that
    was working perfectly.

    `latest` asks for the newest row of all, which is right for a page and wrong
    here in the opposite direction: a report about July must not quote a figure
    computed in September. A historical document that silently refreshes is not a
    document.

    A metric with no row at all is still **absent from the mapping**, exactly as in
    `on_date` -- "never computed" and "computed and declined" stay distinguishable,
    which is what `unavailable_reason` exists for.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (metric)
               metric, metric_date, value, unavailable_reason, n_obs, n_holdings,
               window_days, computed_at
        FROM portfolio_metric
        WHERE user_id = %s AND metric_date <= %s
        ORDER BY metric, metric_date DESC
        """,
        (user_id, day),
    )
    return {row["metric"]: StoredMetric(**row) for row in await cur.fetchall()}


async def latest(conn: AsyncConnection, user_id: int, metric: str) -> StoredMetric | None:
    """The most recent stored row for one metric, whatever day it is from.

    For a reader that wants the best answer there is rather than one particular
    day -- a report's risk section, or a page. **Not** for the evaluator, which
    must read the day it is evaluating: a threshold crossed a week ago and not
    since is not a threshold crossed today, and reading the latest row would make
    a stalled job look like a steady signal. That is the same split `latest_daily`
    grew a `src` parameter for.
    """
    cur = await conn.execute(
        """
        SELECT metric, metric_date, value, unavailable_reason, n_obs, n_holdings,
               window_days, computed_at
        FROM portfolio_metric
        WHERE user_id = %s AND metric = %s
        ORDER BY metric_date DESC
        LIMIT 1
        """,
        (user_id, metric),
    )
    row = await cur.fetchone()
    return StoredMetric(**row) if row else None
