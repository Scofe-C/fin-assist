"""evaluate_alerts -- the once-a-minute alert evaluation.

Block 01 section 7: every minute, T1 only, zero external calls. It reads the
last price Redis already holds and the reference bar Postgres already holds, so
a slow provider cannot slow the evaluation down and a dead provider surfaces as
INSUFFICIENT_DATA rather than as a hung job.

The handler is four lines because it is supposed to be. It receives the runner's
open transaction and hands it to the service, which is what puts the state
write, the `alert_event` append, the `outbox` insert and the job being marked
done into one commit.

Ingestion and evaluation are independent rhythms (Block 01 section 3). Changing
this job's cadence must not change alerting behaviour -- the state machine keys
off `condition_met_since`, never off how many times it has run. If a cadence
change ever changes behaviour, that is a bug, and
`tests/unit/test_alert_engine.py::test_the_evaluation_cadence_is_a_performance_dial_only`
is the test that says so.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.services import alerts
from app.services.jobs.registry import EmptyPayload, JobMeta, register
from app.store.redis import get_client


@register("evaluate_alerts", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    # meta.traceparent is the job's own, propagated from whatever enqueued it,
    # so one X-Trace-Id greps from the tick through the evaluation to the mail.
    await alerts.evaluate(conn, get_client(), meta.traceparent)
