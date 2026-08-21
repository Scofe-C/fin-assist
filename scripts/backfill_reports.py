"""Write the monthly reports for periods that closed before this system existed.

    uv run python scripts/backfill_reports.py --user 1 --dry-run
    uv run python scripts/backfill_reports.py --user 1 --months 12
    uv run python scripts/backfill_reports.py --user 1 --months 6 --narrative

THIS IS NOT A GATE. It writes to the database, and with `--narrative` it spends
money, so it is never in check_all.py.

Block 07 section 2.5. The stub this replaces assumed a report needs the system to
have been running for a period, and that assumption is wrong: `txn` carries
`trade_date`, `daily_bar` reaches three years back, so `positions_as_of(any past
date)` has been answerable since the first row was loaded. **The whole history is
computable.** What was missing was something to ask for it.

## It sends no mail, and that is structural rather than a flag

Section 2.5 is explicit and its reason is not about data quality: nobody wants to
receive twelve emails at once. So this script does not take a `--no-mail` option
that somebody could invert. It calls `store/report.freeze_facts` directly, and the
`outbox` row is written by `agent_report` -- a scheduled job this script never
runs. There is no path from here to SMTP to disable.

`--narrative` enqueues `report_narrative` with `outbox_id=None`, which that handler
reads as "no mail is waiting for this paragraph". The prose lands in the archive
and on the page, and nothing is sent.

## What a backfilled report cannot say, and why nothing here arranges it

Section 2.5 names three fields that must be unavailable in a backfill. All three
already are, and none of them by a parameter this script passes:

- `alerts` asks `store/jobs.earliest_done_at('evaluate_alerts')` and returns
  `system_not_running_in_period` when the period starts before alerting did. A
  flag passed in from here would have been right for a backfill and **wrong** for
  the case that matters -- a scheduled report for a week the queue slept through
  would say `fired: 0` and read as a quiet week.
- `data_quality.stale_instruments` is unconditionally
  `not_meaningful_for_closed_period`: current-price freshness is not a fact about
  a period that ended.
- News has no producer in this build at all.

That is the good outcome -- no facts change and no backfill-only code path -- but
it is only good if it is asserted, so `tests/contract/test_report_backfill.py`
does.

## Monthly only

Section 2.5 says twelve months. Weekly is not offered: fifty-two weekly reports is
fifty-two model calls for the same year at four times the cost, and the weekly
`attribution` list is trimmed anyway (`_trim_weekly`). Nothing stops a later
caller passing `weekly`; nothing today asks to.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.domain import market_clock, report_period  # noqa: E402
from app.domain.ledger import UnfoldableTxnError  # noqa: E402
from app.services import report as report_service  # noqa: E402
from app.services.ingest_poll import settled_utc_day  # noqa: E402
from app.services.jobs.handlers import report_narrative  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.store import jobs as job_store  # noqa: E402
from app.store import report as report_store  # noqa: E402
from app.store import users as user_store  # noqa: E402
from app.tracing import new_traceparent  # noqa: E402

FALLBACK_URL = "postgresql://fin:fin@localhost:5432/fin"

# Section 2.5's own number, as a ceiling rather than a default suggestion. Twelve
# narratives is about $0.5; a caller who typed 120 by accident would find out from
# the bill. The facts half is free, but a run that writes ten years of documents
# nobody asked for is still a run somebody has to undo.
MAX_PERIODS = 12

# Backfilled periods are, by definition, ones no schedule produced. Weekly exists
# in `PERIOD_KINDS` and is deliberately not offered here; see the module docstring.
PERIOD_KIND = "monthly"


def host_url() -> str:
    """Where to reach Postgres from the host; inside compose the name differs."""
    from os import environ
    from urllib.parse import urlsplit

    override = environ.get("TEST_DATABASE_URL")
    if override:
        return override
    configured = get_settings().database_url
    if urlsplit(configured).hostname in ("postgres", "redis"):
        return FALLBACK_URL
    return configured


def periods_back(count: int, calendar: str) -> list[report_period.Period]:
    """The `count` most recent monthly periods that have closed, oldest first.

    Anchored on `settled_utc_day` rather than on today, for the reason
    `agent_report` gives: the poller's bookkeeping stamp is what "the data is in"
    means, and a period whose last day has no bars yet is not one to freeze.

    Oldest first so that a run interrupted half way has written a contiguous run
    of the *earliest* periods -- and `prev_period` in each document then points at
    one that already exists, instead of at a gap.
    """
    current = report_period.period_containing(PERIOD_KIND, settled_utc_day(), calendar)
    out: list[report_period.Period] = []
    period = report_period.previous_period(current)
    while len(out) < count:
        out.append(period)
        period = report_period.previous_period(period)
    return list(reversed(out))


@dataclass(frozen=True, slots=True)
class Counts:
    """What one run did, as something a test can assert over.

    Returned rather than printed for the reason `services/alerts.EvalResult` is:
    the loop below is the whole of this script's behaviour, and a claim about it
    that can only be made by reading stdout is a claim nothing checks.
    """

    written: int = 0
    skipped: int = 0
    refused: int = 0
    queued: int = 0


async def write_periods(
    conn: AsyncConnection,
    *,
    user_id: int,
    periods: Sequence[report_period.Period],
    narrative: bool,
    traceparent: str,
    log: Callable[[str], None] = print,
) -> Counts:
    """Freeze each period, and optionally ask for prose about it.

    Takes a connection rather than opening one, so `tests/contract/` can drive it
    inside a transaction that rolls back. That matters more here than convenience:
    the claim worth testing is that this writes **no `outbox` row on any path**,
    and a function that owns its own connection can only be asked that question by
    running the whole script against a real database and then counting.
    """
    counts = Counts()
    for period in periods:
        existing = await report_store.by_period(
            conn, user_id=user_id, period_kind=period.kind, period_start=period.start
        )
        if existing is not None and existing.status != "pending":
            counts = replace(counts, skipped=counts.skipped + 1)
            log(f"  {period.start} .. {period.end}  already frozen (#{existing.id})")
            continue
        try:
            facts = await report_service.build_facts(conn, user_id=user_id, period=period)
        except (market_clock.CalendarUnavailable, UnfoldableTxnError) as exc:
            # The same two refusals `agent_report` makes, for the same reason: a
            # document that cannot state its own frame, or whose ledger will not
            # fold, is one this archive is better without. Named rather than
            # counted, because in a backfill a run of them at the old end of the
            # window is the expected shape -- it is where the ledger stops -- and a
            # bare count would look like a fault.
            counts = replace(counts, refused=counts.refused + 1)
            log(f"  {period.start} .. {period.end}  refused: {type(exc).__name__}")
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
        if not wrote:
            counts = replace(counts, skipped=counts.skipped + 1)
            log(f"  {period.start} .. {period.end}  already frozen (#{report_id})")
            continue
        counts = replace(counts, written=counts.written + 1)
        note = ""
        if narrative:
            # No `outbox_id`, which the handler reads as "no mail is waiting". That
            # is the whole of section 2.5's zero-mail rule: there is no flag to
            # invert and no branch to get wrong, because the only thing that ever
            # writes a report mail is `agent_report`, and this script does not run
            # it.
            #
            # The same idempotency key that job uses, so a period this script wrote
            # and a schedule later reaches cannot produce two paid turns for one
            # report.
            enqueued = await job_store.enqueue(
                conn,
                report_narrative.KIND,
                {"report_id": report_id, "user_id": user_id},
                traceparent,
                idempotency_key=f"report:{report_id}",
            )
            if enqueued is not None:
                counts = replace(counts, queued=counts.queued + 1)
                note = "  + narrative queued"
        log(f"  {period.start} .. {period.end}  written (#{report_id}){note}")
    return counts


async def backfill(*, user_id: int, months: int, narrative: bool, dry_run: bool) -> int:
    conn = await AsyncConnection.connect(host_url(), row_factory=dict_row, autocommit=False)
    try:
        user = await user_store.fetch(conn, user_id=user_id)
        if user is None:
            print(f"no such user: {user_id}")
            return 1
        try:
            calendar = report_period.calendar_for(user["base_currency"])
        except report_period.UnknownReportingCalendar as exc:
            print(f"refused: {exc}")
            return 1

        periods = periods_back(months, calendar)
        print(
            f"user {user_id} ({user['base_currency']}, {calendar}): "
            f"{len(periods)} {PERIOD_KIND} period(s), "
            f"{periods[0].start} .. {periods[-1].end}"
        )
        if dry_run:
            for period in periods:
                existing = await report_store.by_period(
                    conn, user_id=user_id, period_kind=period.kind, period_start=period.start
                )
                state = "already frozen" if existing else "would write"
                print(f"  {period.start} .. {period.end}  {state}")
            print("dry run; nothing written")
            return 0

        counts = await write_periods(
            conn,
            user_id=user_id,
            periods=periods,
            narrative=narrative,
            traceparent=new_traceparent(),
        )
        await conn.commit()
        print(
            f"written {counts.written}, already frozen {counts.skipped}, "
            f"refused {counts.refused}, narratives queued {counts.queued}"
        )
        if narrative and counts.queued:
            print(
                f"the worker will spend about ${counts.queued * 0.02:.2f}; "
                "no mail is queued and none will be sent"
            )
        return 0
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", type=int, required=True, help="app_user.id to backfill")
    parser.add_argument(
        "--months",
        type=int,
        default=MAX_PERIODS,
        help=f"how many closed monthly periods to write, at most {MAX_PERIODS}",
    )
    parser.add_argument(
        "--narrative",
        action="store_true",
        help="also queue one model turn per report; costs money, sends no mail",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan and stop")
    args = parser.parse_args()

    if not 1 <= args.months <= MAX_PERIODS:
        print(f"--months must be between 1 and {MAX_PERIODS}")
        return 2
    if sys.platform == "win32":
        # psycopg3's async path cannot run on the Proactor loop. Four other scripts
        # in this directory carry this line and this one did not, so it could not run
        # at all on the platform this project is developed on -- and it failed as a
        # 30-second `PoolTimeout` behind five "cannot use the 'ProactorEventLoop'"
        # lines, which names psycopg rather than the missing policy. Found by writing
        # a throwaway script that read like this one and hitting the same wall.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(
        backfill(
            user_id=args.user,
            months=args.months,
            narrative=args.narrative,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
