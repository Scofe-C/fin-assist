"""`backfill_reports`: twelve months of documents and no email at all.

Block 07 section 2.5. The stub this replaces assumed a report needs the system to
have been running for a period; `txn.trade_date` and three years of `daily_bar`
say otherwise, so the whole history has always been computable and what was
missing was something to ask for it.

Two claims need a real database and neither is about arithmetic.

**Zero mail.** Section 2.5's reason is not data quality -- it is that nobody wants
to receive twelve emails at once. The mechanism is that `agent_report` is the only
thing that writes a report mail and this script does not run it, so the guard is
an absence, and an absence is exactly what a test has to be pointed at
deliberately.

**The three fields a backfilled report cannot state**, which section 2.5 lists and
which this build already gets right without a backfill-only code path. That is the
good outcome, and it is only good if somebody checks: a flag passed down from the
script would have been right here and wrong for a scheduled report covering a week
the queue slept through, which would then have read as a quiet week.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import psycopg
import pytest

from app.domain.report_period import Period
from app.store import report as report_store

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.backfill_reports import (  # noqa: E402
    MAX_PERIODS,
    periods_back,
    write_periods,
)

pytestmark = pytest.mark.asyncio

# A user of this file's own. `report` has a production writer and
# `backfill_reports` can legitimately write **any** period inside the captured
# calendar, so there is no date this suite could claim by being unlikely -- which
# is the correction `tests/contract/test_reports.py` already had to make. The
# ledger is empty, and that costs nothing here: the three fields section 2.5 is
# about are refused for reasons that have nothing to do with holdings.
FIXTURE_USER = 900_004
XNYS = "XNYS"
TRACEPARENT = "00-" + "b" * 32 + "-" + "c" * 16 + "-01"

# Two months well inside the captured calendar and well before this system ran, so
# `sessions_count` can answer and `alerts` cannot. Two rather than one, because the
# claims about a second run and about contiguity both need more than a single row.
PERIODS = [
    Period("monthly", date(2026, 4, 1), date(2026, 4, 30), XNYS),
    Period("monthly", date(2026, 5, 1), date(2026, 5, 31), XNYS),
]


@pytest.fixture(autouse=True)
async def fixture_user(conn: psycopg.AsyncConnection):
    """Isolation by construction rather than by a date nobody is expected to use.

    The first draft of this file scoped itself to two months in 2026 belonging to
    the seeded user, on the grounds that they were old. They were not free: the dev
    database already held real reports there, with narratives hanging off them, and
    the teardown failed on the foreign key rather than quietly destroying an
    archive -- which is the good version of that mistake.
    """
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
        ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
        """,
        (FIXTURE_USER, f"backfill-{FIXTURE_USER}@example.test"),
    )
    await _purge(conn)
    yield
    await _purge(conn)
    await conn.execute("DELETE FROM app_user WHERE id = %s", (FIXTURE_USER,))


async def _purge(conn: psycopg.AsyncConnection) -> None:
    await conn.execute(
        "DELETE FROM job WHERE kind = 'report_narrative' AND idempotency_key IN "
        "(SELECT 'report:' || id FROM report WHERE user_id = %s)",
        (FIXTURE_USER,),
    )
    await conn.execute(
        "UPDATE report SET delivered_narrative_id = NULL WHERE user_id = %s",
        (FIXTURE_USER,),
    )
    await conn.execute(
        "DELETE FROM report_narrative WHERE report_id IN "
        "(SELECT id FROM report WHERE user_id = %s)",
        (FIXTURE_USER,),
    )
    await conn.execute("DELETE FROM report WHERE user_id = %s", (FIXTURE_USER,))


async def _mail_count(conn: psycopg.AsyncConnection) -> int:
    """Report mails anywhere on the box.

    Deliberately unscoped, and that is safe precisely because the claim is that
    this number does not move. Scoping it to these two periods would make the test
    pass even if the script mailed about something else entirely.
    """
    cur = await conn.execute(
        "SELECT count(*) AS n FROM outbox WHERE alert_event_id IS NULL "
        "AND payload ? 'report_id'"
    )
    return (await cur.fetchone())["n"]


# -- no mail on any path ---------------------------------------------------------


async def test_a_backfill_writes_reports_and_no_mail(conn: psycopg.AsyncConnection):
    """Section 2.5's rule, asserted on the count rather than on a flag.

    There is no `--no-mail` option for somebody to invert, and no branch in
    `write_periods` deciding not to send: the `outbox` row for a report is written
    by `agent_report`, which this script does not run.
    """
    before = await _mail_count(conn)

    counts = await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS,
        narrative=False,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )

    assert counts.written == len(PERIODS)
    assert await _mail_count(conn) == before


async def test_asking_for_prose_still_sends_nothing(conn: psycopg.AsyncConnection):
    """`--narrative` is the branch where a mail could plausibly have crept in.

    It queues a `report_narrative` job with no `outbox_id`, which that handler
    reads as "no mail is waiting" and skips its own attach. Twelve months of prose,
    zero emails.
    """
    before = await _mail_count(conn)

    counts = await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS,
        narrative=True,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )

    assert counts.queued == len(PERIODS)
    assert await _mail_count(conn) == before

    cur = await conn.execute(
        "SELECT payload FROM job WHERE kind = 'report_narrative' "
        "AND idempotency_key IN (SELECT 'report:' || id FROM report WHERE user_id = %s)",
        (FIXTURE_USER,),
    )
    payloads = [row["payload"] for row in await cur.fetchall()]
    assert payloads
    assert all("outbox_id" not in payload for payload in payloads)


async def test_a_second_run_re_freezes_nothing_and_queues_nothing(
    conn: psycopg.AsyncConnection,
):
    """Running it twice is what somebody does when the first run was interrupted.

    `freeze_facts` returns `wrote=False`, the loop acts on it, and no second paid
    turn is requested for a report that already has one queued -- which the
    `report:{id}` idempotency key would refuse anyway.
    """
    first = await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS,
        narrative=True,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )
    second = await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS,
        narrative=True,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )

    assert first.written == len(PERIODS)
    assert second.written == 0
    assert second.skipped == len(PERIODS)
    assert second.queued == 0


# -- what a backfilled report cannot say -----------------------------------------


async def test_alerts_says_it_was_not_watching_rather_than_that_nothing_fired(
    conn: psycopg.AsyncConnection,
):
    """Section 2.5's own example, and the project's oldest invariant.

    `{"fired": 0}` means a quiet month; `available: false` means we do not know,
    and a narrative reading the second as the first is a hallucination. The claim
    is evidence rather than a parameter: `_alerts_facts` asks
    `earliest_done_at('evaluate_alerts')`, so it is a fact about what ran.
    """
    await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS[:1],
        narrative=False,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )

    stored = await report_store.by_period(
        conn,
        user_id=FIXTURE_USER,
        period_kind=PERIODS[0].kind,
        period_start=PERIODS[0].start,
    )
    assert stored is not None
    assert stored.facts["alerts"] == {
        "available": False,
        "reason": "system_not_running_in_period",
    }
    assert "fired" not in stored.facts["alerts"]


async def test_current_price_freshness_is_not_a_fact_about_a_closed_period(
    conn: psycopg.AsyncConnection,
):
    """The third field on section 2.5's list, and it needs no backfill branch.

    `stale_instruments` is about whether a quote is fresh *now*. A period that
    ended has no now, so this refuses unconditionally -- for a scheduled report as
    well as a backfilled one.
    """
    await write_periods(
        conn,
        user_id=FIXTURE_USER,
        periods=PERIODS[:1],
        narrative=False,
        traceparent=TRACEPARENT,
        log=lambda _line: None,
    )

    stored = await report_store.by_period(
        conn,
        user_id=FIXTURE_USER,
        period_kind=PERIODS[0].kind,
        period_start=PERIODS[0].start,
    )
    assert stored is not None
    assert stored.facts["data_quality"]["stale_instruments"] == {
        "available": False,
        "reason": "not_meaningful_for_closed_period",
    }


# -- the window it walks ----------------------------------------------------------


async def test_the_window_is_closed_periods_oldest_first():
    """Oldest first so an interrupted run leaves a contiguous run of the earliest.

    `prev_period` in each document then points at one that already exists rather
    than at a gap -- and the current period is excluded outright, because a period
    that has not closed is not one to freeze.
    """
    walked = periods_back(MAX_PERIODS, XNYS)

    assert len(walked) == MAX_PERIODS
    assert walked == sorted(walked, key=lambda period: period.start)
    assert all(period.kind == "monthly" for period in walked)
    # Contiguous: each period begins the day after the one before it ends. `strict`
    # is off because the two sequences differ in length by one by construction --
    # that is what pairing consecutive elements is.
    assert all(
        later.start.toordinal() == earlier.end.toordinal() + 1
        for earlier, later in zip(walked, walked[1:], strict=False)
    )
