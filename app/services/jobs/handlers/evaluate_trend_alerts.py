"""evaluate_trend_alerts -- the once-a-day portfolio-scoped alert evaluation.

Block 01 section 7 and Block 07 section 1.4. Every portfolio-scoped rule, once,
against the metrics `compute_portfolio_metric` wrote for the same trading day.
Zero external calls.

Separate from `evaluate_alerts` by dependency chain and not by convenience. The
minute job has no prerequisites and must keep none; this one cannot run before two
other kinds have finished, and a single job would make the every-minute path check
those preconditions 1440 times a day for inputs that change once. Block 07 section
1.4 makes the same argument from the other side: at a daily cadence, evaluating
per minute would run the identical input 1440 times.

The state machine is unchanged, and that is the claim worth testing rather than
restating: `condition_met_since` is a timestamp, so "sustained three days" is
`sustain_seconds: 259200` and needs no second notion of duration. Had the FSM
counted evaluations, the daily and minute rhythms would have needed two semantics.

One thing the daily cadence does change, and it is not in the FSM. `sustain_seconds`
and `cooldown_minutes` are compared against wall-clock instants, so a rule written
with an exact multiple of a day -- `cooldown_minutes: 1440` -- can be suppressed by
a few seconds of scheduling jitter and silently skip a day. `max_per_trading_day`
is checked first and is already the once-a-day control, so a daily rule wants a
cooldown slightly under a day rather than exactly one. Recorded here because the
symptom reads like a broken state machine and the cause is a rule parameter.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.services import alerts
from app.services.jobs.registry import EmptyPayload, JobMeta, PrerequisiteNotReady, register
from app.store import jobs as job_store

log = get_logger(__name__)

# The metrics have to exist before a threshold can be compared to one. Note this is
# the *metric* job and not `daily_bars`: depending on the further-upstream kind
# would let this run on a day whose bars arrived and whose metrics did not, which is
# the case that produces "no row" rather than a number.
REQUIRES = "compute_portfolio_metric"


@register("evaluate_trend_alerts", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    if meta.trading_day is None:
        raise ValueError(
            "evaluate_trend_alerts needs a trading_day: it reads the metrics for "
            "that day and looks its prerequisite up by it"
        )

    if not await job_store.is_kind_done(conn, REQUIRES, meta.trading_day):
        raise PrerequisiteNotReady(
            f"{REQUIRES} has not completed for {meta.trading_day.isoformat()}"
        )

    # meta.traceparent is the job's own, so one X-Trace-Id greps from the metric
    # computation through the transition to the mail -- the same chain the
    # walking-skeleton acceptance follows on the minute path.
    result = await alerts.evaluate_trend(
        conn, meta.traceparent, trading_day=meta.trading_day
    )
    log.info(
        "trend alerts evaluated",
        extra={
            "job_id": meta.id,
            "trading_day": meta.trading_day.isoformat(),
            "evaluated": result.evaluated,
            "transitions": result.transitions,
            "notifications": result.notifications,
            "insufficient": result.insufficient,
            "unsupported": result.unsupported,
            "stale": result.stale,
        },
    )
