"""agent_report -- freeze the facts for every reporting period that has closed.

Block 01 section 7 and Block 07 section 2. One kind, a daily rhythm, and zero
external calls: this handler computes numbers and writes `report` rows. The
narrative that the kind is named after is a separate job, for the reason
`enrich_alert_narrative` is separate from `evaluate_alerts` -- a model call needs
its own budget, its own retry ladder and its own `dead` semantics, and a
per-user-per-day job cannot carry a per-report payload.

The name stays `agent_report` because Block 01 section 7's job table is a tracked
document that already lists it, and renaming a row there is a larger change than
the misnomer is a cost.

## Why one daily kind rather than a weekly bucket and a monthly one

A bucket function maps `now` to a bucket string; the scheduler enqueues **every**
kind on **every** tick and `UNIQUE (kind, idempotency_key)` collapses the
duplicates. So a weekly bucket does not mean "runs on Friday" -- it means the
dedupe key changes at the ISO week boundary, and the job therefore runs on Monday
at 00:00 UTC. Three consequences, and the third decides it:

1. Block 07 section 2.4's schedule ("Friday / the last trading day of the month")
   is not expressible as a bucket at all.
2. `monthly_bucket` already exists and would fire a monthly report on the 1st, so
   the two kinds would not even share a rhythm with each other.
3. **A weekly-bucketed job that dies loses the week permanently.** The runner
   retries a prerequisite five times over about an hour; past that the job is
   `dead` and the bucket does not recur for seven days. A daily kind gets a fresh
   attempt every 24 hours, and with the bounded catch-up below it produces the
   missed week the moment the chain recovers. Self-healing beats a tidier cadence.

## Two dates, and they must not be merged

`meta.trading_day` is `ingest_poll.settled_utc_day` -- a poller bookkeeping stamp,
venue-agnostic, meaning "the nightly run whose data day is D has completed". It is
used here for exactly one thing: `is_kind_done`, where it **must** be the same
function `compute_portfolio_metric` was stamped with or the prerequisite never
matches and this job dies every day saying only "waiting".

Which periods have closed is a different question, and it is arithmetic:
`period.end <= trading_day`. `domain/report_period` answers it without touching
the captured calendar at all, which is what keeps `period_start` -- a component of
`report`'s unique key -- from moving if that capture is ever re-run.
"""

from __future__ import annotations

import logging

from psycopg import AsyncConnection

from app.domain import market_clock, report_period
from app.domain.ledger import UnfoldableTxnError
from app.services import report as report_service
from app.services.jobs.handlers import report_narrative as narrative_handler
from app.services.jobs.registry import EmptyPayload, JobMeta, PrerequisiteNotReady, register
from app.settings import get_settings, report_base_url
from app.store import jobs as job_store
from app.store import outbox as outbox_store
from app.store import report as report_store
from app.store import users as user_store

log = logging.getLogger(__name__)

# The metric job, not `daily_bars`. `_risk_facts` reads `portfolio_metric`, so
# depending on the further-upstream kind would let a report be written for a day
# whose bars arrived and whose metrics did not -- and that report would then say
# `metric_not_computed`, permanently, in a document that cannot be rewritten.
REQUIRES = "compute_portfolio_metric"


@register("agent_report", EmptyPayload)
async def handle(conn: AsyncConnection, payload: EmptyPayload, meta: JobMeta) -> None:
    if meta.trading_day is None:
        raise ValueError(
            "agent_report needs a trading_day: it looks its prerequisite up by one, "
            "and the stamp must come from the same function compute_portfolio_metric "
            "was stamped with or is_kind_done can never match"
        )

    if not await job_store.is_kind_done(conn, REQUIRES, meta.trading_day):
        raise PrerequisiteNotReady(
            f"{REQUIRES} has not completed for {meta.trading_day.isoformat()}"
        )

    written = 0
    skipped = 0
    refused = 0
    for user_id in await user_store.all_ids(conn):
        user = await user_store.fetch(conn, user_id=user_id)
        if user is None:
            # `all_ids` and this read share a connection, so this cannot happen --
            # and it is refused rather than defaulted anyway, because the two
            # defaults it would need are not alike. A missing `base_currency` has a
            # sane fallback; a missing address does not, and `to: ""` is a missing
            # recipient rendered as a value, on the one channel with no undo. It
            # would reach `send_outbox` five minutes later as a
            # `PermanentSendError` an operator has to interpret.
            log.warning("user vanished between reads; no report written",
                        extra={"user_id": user_id})
            refused += 1
            continue
        base_currency = user["base_currency"]
        try:
            calendar = report_period.calendar_for(base_currency)
        except report_period.UnknownReportingCalendar:
            # Not a failure of this run. A base currency nobody has decided a
            # reporting calendar for has no auditable period boundary, and a report
            # written against a guessed one would carry that guess in every figure.
            log.warning(
                "no reporting calendar for this user; no report written",
                extra={"user_id": user_id, "base_currency": base_currency},
            )
            refused += 1
            continue

        for period in report_period.periods_closed_on(meta.trading_day, calendar):
            existing = await report_store.by_period(
                conn,
                user_id=user_id,
                period_kind=period.kind,
                period_start=period.start,
            )
            if existing is not None and existing.status != "pending":
                skipped += 1
                continue
            try:
                facts = await report_service.build_facts(
                    conn, user_id=user_id, period=period
                )
            except market_clock.CalendarUnavailable as exc:
                # `period.sessions_count` is the frame every other number hangs
                # off, and section 2.3 put it in `facts` so the boundary would be
                # auditable. A document that cannot state its own frame fails that
                # requirement, so nothing is written -- an archive with a hole
                # rather than an archive with a lie.
                log.warning(
                    "period is outside the captured calendar; no report written",
                    extra={
                        "user_id": user_id,
                        "period": period.start.isoformat(),
                        "coverage": exc.coverage,
                    },
                )
                refused += 1
                continue
            except UnfoldableTxnError as exc:
                # Nothing about this period is knowable, not even the valuation
                # frame, so there is no row to write. `report.facts` is NOT NULL,
                # which is what makes "no row" and "a failed row" different things
                # rather than two spellings of one.
                log.warning(
                    "ledger cannot be folded; no report written",
                    extra={
                        "user_id": user_id,
                        "period": period.start.isoformat(),
                        "error": str(exc),
                    },
                )
                refused += 1
                continue

            report_id, wrote = await report_store.freeze_facts(
                conn,
                user_id=user_id,
                period_kind=period.kind,
                period_start=period.start,
                period_end=period.end,
                facts=facts,
                facts_version=report_service.FACTS_VERSION,
            )
            if wrote:
                written += 1
                # The mail, written **complete**, in this same transaction.
                #
                # This is where Block 07 section 2.6's hardest requirement is met
                # structurally rather than by a branch: a report whose narrative
                # never arrives must still produce a mail. Enqueuing from the
                # narrative job instead would put the mail behind the one step that
                # is allowed to fail -- a job that went `dead` would leave a
                # `facts_ready` report and total silence, which is exactly the
                # state 2.6 says must still be delivered.
                #
                # It is also the outbox's own founding argument, unchanged since
                # Block 01 section 2: the figures being frozen and the mail that
                # reports them commit together or not at all.
                #
                # `alert_event_id` stays NULL -- there is no alert here, and
                # `outbox.latest_by_alert` joins that column, so a report mail is
                # invisible to the alerts page by construction rather than by a
                # filter somebody has to remember.
                outbox_id = await outbox_store.enqueue(
                    conn,
                    dedup_key=report_service.report_dedup_key(
                        user_id=user_id,
                        period_kind=period.kind,
                        period_start=period.start,
                    ),
                    channel=report_service.MAIL_CHANNEL,
                    payload=report_service.mail_payload(
                        to=user["email"],
                        report_id=report_id,
                        period_kind=period.kind,
                        period_start=period.start,
                        period_end=period.end,
                        facts=facts,
                        base_url=report_base_url(get_settings()),
                    ),
                    traceparent=meta.traceparent,
                    delay=outbox_store.REPORT_NARRATIVE_WINDOW,
                )
                # The prose is a second kind, enqueued here and in this same
                # transaction: the figures being frozen and the request to write
                # about them commit together or not at all, which is the outbox
                # argument applied to a job rather than to a mail.
                #
                # Only on the branch that actually froze. An already-frozen period
                # is the ordinary answer on a catch-up run, and re-requesting a
                # narrative for it would spend a paid turn to produce a second
                # version nobody asked for -- `publish` would refuse to deliver it
                # anyway.
                #
                # `idempotency_key` is the report's own identity rather than a
                # bucket string. `UNIQUE (kind, idempotency_key)` then makes "one
                # narrative request per report" structural, in the same way the
                # scheduler's buckets make "one run per tick" structural.
                #
                # `outbox_id` travels with it so the narrative has somewhere to be
                # merged into. `None` is a real value here and means "no mail is
                # waiting" -- which is what `scripts/backfill_reports.py` produces,
                # and the reason that script can enqueue prose without any risk of
                # sending twelve emails.
                await job_store.enqueue(
                    conn,
                    narrative_handler.KIND,
                    {
                        "report_id": report_id,
                        "user_id": user_id,
                        "outbox_id": outbox_id,
                    },
                    meta.traceparent,
                    idempotency_key=f"report:{report_id}",
                )
            else:
                skipped += 1
            log.info(
                "report facts frozen" if wrote else "report already frozen",
                extra={
                    "job_id": meta.id,
                    "user_id": user_id,
                    "report_id": report_id,
                    "period_kind": period.kind,
                    "period_start": period.start.isoformat(),
                },
            )

    log.info(
        "report periods considered",
        extra={
            "job_id": meta.id,
            "trading_day": meta.trading_day.isoformat(),
            "written": written,
            "skipped": skipped,
            "refused": refused,
        },
    )
