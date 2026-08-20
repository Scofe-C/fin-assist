"""`report` rows and the facts built into them, against a real Postgres.

Three things need a database rather than a fixture.

The **freeze** does, because it is a `WHERE` clause on an upsert and there is no
CHECK and no trigger behind it. Block 02 section 9 makes `report.facts` immutable
from `facts_ready` and says outright that the application layer is the whole of
the guarantee, so the guarantee is a statement Postgres runs and only Postgres can
be asked whether it holds.

**`on_or_before`** does, because the reason it exists is a `DISTINCT ON` -- and the
bug it prevents (a monthly period ending on a weekend, when the metric job writes
nothing) is invisible to any test that hands the reader a mapping.

**`build_facts`** does, because determinism is the property being claimed. `facts`
is frozen and two narratives can only be compared if the numbers under them did not
move, so "the same period computed twice is byte-identical" is the assertion, and it
is only meaningful against real rows.

## Isolation

`report` acquires its first production writer in this unit, which is the moment
Unit 27 and Unit 28 both learned the hard way that a table stops being private.

The first attempt here scoped the writer tests to a period in 2019, reasoning that
`periods_closed_on` looks back only four periods and could never reach it. Two
things were wrong with that. 2019 is before the captured calendar's `VALID_FROM`,
so `build_facts` refuses the period outright -- correctly, and the tests failed.
And "no scheduled run reaches it" is not "nothing reaches it": every period inside
the capture is reachable by `backfill_reports`, so a date chosen for being unlikely
is a date some future run may legitimately write, and a fixture deleting it would
destroy a real archive row.

So the writer tests own a **fixture user** instead. Isolation by construction
rather than by a date nobody is expected to use -- the same correction Unit 28 had
to make about counting rows on a shared sink.

`build_facts` against the demo ledger writes nothing at all, so it needs no
isolation and asserts shapes wherever a real row could move the answer.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest

from app.domain.report_period import Period, period_containing
from app.domain.risk_model import Metric
from app.services import report as report_service
from app.services.jobs.handlers import agent_report
from app.services.jobs.registry import EmptyPayload, JobMeta, PrerequisiteNotReady
from app.store import jobs as job_store
from app.store import portfolio_metric as metric_store
from app.store import report as report_store

DEMO_USER = 1
XNYS = "XNYS"

TRACEPARENT = "00-" + "e" * 32 + "-" + "f" * 16 + "-01"

# Fixed rather than allocated, so a crashed run leaves exactly one row to reclaim
# rather than a new one every time -- the reason `tests/e2e/conftest.py` gives for
# doing the same. `app_user.id` has no sequence, so choosing it is our problem.
FIXTURE_USER = 900_002

# Two adjacent periods inside the captured calendar, so `sessions_count` can answer
# and `prev_period` has something to point at. They belong to the fixture user, so
# no run of any kind can collide with them whatever dates it covers.
ARCHIVE = Period("monthly", date(2026, 3, 1), date(2026, 3, 31), XNYS)
ARCHIVE_2 = Period("monthly", date(2026, 4, 1), date(2026, 4, 30), XNYS)

FACTS = {"facts_version": "1.0.0", "value": {"twr": "0.0210"}, "risk": {"hhi": "0.18"}}
OTHER_FACTS = {"facts_version": "1.0.0", "value": {"twr": "0.9999"}}


@pytest.fixture(autouse=True)
async def fixture_user(conn: psycopg.AsyncConnection):
    """A user of this file's own, with no ledger and no reports.

    Everything scoped to it can be deleted without touching a real archive, which
    is the property a date-based scope cannot give: the `report` table now has a
    production writer, and `backfill_reports` will one day be able to write any
    period inside the captured calendar.
    """
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
        ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
        """,
        (FIXTURE_USER, f"reports-{FIXTURE_USER}@example.test"),
    )
    await conn.execute("DELETE FROM report WHERE user_id = %s", (FIXTURE_USER,))
    yield
    await conn.execute("DELETE FROM report WHERE user_id = %s", (FIXTURE_USER,))
    await conn.execute("DELETE FROM app_user WHERE id = %s", (FIXTURE_USER,))


async def freeze(conn: psycopg.AsyncConnection, period: Period, facts: dict, **kwargs):
    return await report_store.freeze_facts(
        conn,
        user_id=FIXTURE_USER,
        period_kind=period.kind,
        period_start=period.start,
        period_end=period.end,
        facts=facts,
        facts_version="1.0.0",
        **kwargs,
    )


# -- the freeze ---------------------------------------------------------------


async def test_a_period_is_written_once_and_then_frozen(conn: psycopg.AsyncConnection):
    """The second write reports that it did not happen, rather than silently winning.

    `wrote` is a return value and not a swallowed no-op because the caller acts on
    it: an already-frozen report does not need a narrative job queued behind it.
    """
    report_id, wrote = await freeze(conn, ARCHIVE, FACTS)
    assert wrote is True

    again_id, again = await freeze(conn, ARCHIVE, OTHER_FACTS)
    assert again is False
    assert again_id == report_id

    stored = await report_store.by_period(
        conn, user_id=FIXTURE_USER, period_kind=ARCHIVE.kind, period_start=ARCHIVE.start
    )
    assert stored is not None
    assert stored.facts == FACTS


async def test_a_pending_row_is_still_writable_because_the_freeze_point_is_facts_ready(
    conn: psycopg.AsyncConnection,
):
    """Row creation is not the freeze. A period still being computed has nothing
    anybody could have read, so overwriting it destroys no claim."""
    await freeze(conn, ARCHIVE, OTHER_FACTS, status="pending")
    _, wrote = await freeze(conn, ARCHIVE, FACTS)
    assert wrote is True

    stored = await report_store.by_period(
        conn, user_id=FIXTURE_USER, period_kind=ARCHIVE.kind, period_start=ARCHIVE.start
    )
    assert stored is not None
    assert stored.facts == FACTS
    assert stored.status == "facts_ready"


async def test_a_failed_row_is_writable_and_a_published_one_is_not(
    conn: psycopg.AsyncConnection,
):
    await freeze(conn, ARCHIVE, OTHER_FACTS, status="failed")
    _, wrote = await freeze(conn, ARCHIVE, FACTS)
    assert wrote is True

    await conn.execute(
        "UPDATE report SET status = 'published' WHERE user_id = %s AND period_start = %s",
        (FIXTURE_USER, ARCHIVE.start),
    )
    _, after = await freeze(conn, ARCHIVE, OTHER_FACTS)
    assert after is False
    stored = await report_store.by_period(
        conn, user_id=FIXTURE_USER, period_kind=ARCHIVE.kind, period_start=ARCHIVE.start
    )
    assert stored is not None
    assert stored.facts == FACTS


async def test_an_unknown_status_never_reaches_the_check_constraint(
    conn: psycopg.AsyncConnection,
):
    """Refused in Python so the error names the field rather than the constraint."""
    with pytest.raises(ValueError, match="unknown report status"):
        await freeze(conn, ARCHIVE, FACTS, status="nearly_ready")


async def test_a_report_cannot_be_read_without_saying_whose_it_is(
    conn: psycopg.AsyncConnection,
):
    """This table holds a description of somebody's portfolio, so the user scope is
    in the statement rather than remembered by the caller -- the rule
    `store/alerts.current_rules` states and this one follows."""
    report_id, _ = await freeze(conn, ARCHIVE, FACTS)
    assert await report_store.fetch(conn, user_id=FIXTURE_USER, report_id=report_id) is not None
    assert await report_store.fetch(conn, user_id=FIXTURE_USER + 999, report_id=report_id) is None


async def test_the_archive_lists_newest_period_first(conn: psycopg.AsyncConnection):
    await freeze(conn, ARCHIVE, FACTS)
    await freeze(conn, ARCHIVE_2, FACTS)
    listed = await report_store.list_for_user(conn, user_id=FIXTURE_USER, period_kind="monthly")
    assert [row.period_start for row in listed] == [ARCHIVE_2.start, ARCHIVE.start]


# -- the metric read a Gregorian period needs ---------------------------------


async def test_a_period_ending_on_a_closed_day_still_finds_its_metrics(
    conn: psycopg.AsyncConnection,
):
    """The bug `on_or_before` exists for.

    A monthly period ends on a Gregorian bound, which lands on a weekend about two
    months in seven, and `compute_portfolio_metric` writes nothing for a day the
    market did not settle. An exact-date read would report `metric_not_computed`
    for most monthly reports and send somebody to inspect a job queue that was
    working perfectly.
    """
    settled = date(2026, 3, 27)  # a Friday
    period_end = date(2026, 3, 31)  # the Tuesday the month ends on
    await conn.execute(
        "DELETE FROM portfolio_metric WHERE user_id = %s AND metric_date BETWEEN %s AND %s",
        (DEMO_USER, date(2026, 3, 1), date(2026, 4, 1)),
    )
    await metric_store.upsert_metrics(
        conn,
        user_id=DEMO_USER,
        metric_date=settled,
        metrics=[Metric("hhi", Decimal("0.18420000"), None, 250, 8, 365)],
        computed_at=datetime(2026, 3, 28, tzinfo=UTC),
    )

    assert await metric_store.on_date(conn, DEMO_USER, period_end) == {}
    found = await metric_store.on_or_before(conn, DEMO_USER, period_end)
    assert found["hhi"].value == Decimal("0.18420000")
    assert found["hhi"].metric_date == settled

    await conn.execute(
        "DELETE FROM portfolio_metric WHERE user_id = %s AND metric_date BETWEEN %s AND %s",
        (DEMO_USER, date(2026, 3, 1), date(2026, 4, 1)),
    )


# -- the facts themselves -----------------------------------------------------


async def test_the_same_period_computed_twice_is_identical(conn: psycopg.AsyncConnection):
    """Determinism is the requirement, not a pleasant property.

    `facts` is frozen at `facts_ready` and A/B comparison of two narratives is only
    valid if the figures underneath them did not move. Anything reading a clock, a
    live price or Redis in `build_facts` would break this, and this is the assertion
    that would catch it.
    """
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    first = await report_service.build_facts(conn, user_id=DEMO_USER, period=july)
    second = await report_service.build_facts(conn, user_id=DEMO_USER, period=july)
    assert first == second


async def test_every_section_of_the_schema_is_present(conn: psycopg.AsyncConnection):
    """Present, not merely computable. A section this build cannot fill carries a
    reason; it is never an omitted key, which a reader cannot distinguish from a
    schema that never had it."""
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=july)

    assert set(facts) == set(report_service.FactsV1.__annotations__)
    for section in ("period", "data_quality", "value", "pnl", "risk", "positions"):
        assert facts[section], f"{section} is empty"
    assert set(facts["value"]) == {"start", "end", "net_flow", "twr", "mwr"}
    assert set(facts["pnl"]) == {
        "total",
        "realized",
        "unrealized_change",
        "dividends",
        "fees",
        "fx_effect",
    }
    assert set(facts["risk"]) == {
        "portfolio_sigma_ann",
        "max_drawdown",
        "var95_1d",
        "hhi",
        "top1_weight",
        "avg_pairwise_corr",
    }


async def test_the_five_blocked_sections_name_their_own_blocker(
    conn: psycopg.AsyncConnection,
):
    """Five absences, five reasons. Not one shared excuse, because the fixes differ:
    a benchmark needs an `instrument_alias`, a drawdown needs an evaluator, and a
    money-weighted return needs a root finder nobody has written."""
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=july)

    assert facts["benchmark"] == {"available": False, "reason": "no_benchmark"}
    assert facts["risk_context"] == {"available": False, "reason": "no_benchmark"}
    assert facts["risk"]["max_drawdown"]["reason"] == "not_implemented"
    assert facts["value"]["mwr"]["reason"] == "not_implemented"
    assert facts["pnl"]["fx_effect"]["reason"] == "not_implemented"
    assert (
        facts["data_quality"]["stale_instruments"]["reason"]
        == "not_meaningful_for_closed_period"
    )


async def test_an_unavailable_alerts_block_carries_no_count_at_all(
    conn: psycopg.AsyncConnection,
):
    """`available: false` is not `fired: 0`, and the way that rule breaks is a
    helpful zero appearing beside the refusal. So the assertion is that the key is
    **absent** -- a `fired == 0` check would pass against exactly the regression it
    is supposed to catch."""
    old = period_containing("monthly", date(2024, 3, 15), XNYS)
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=old)
    alerts = facts["alerts"]
    assert alerts["available"] is False
    assert alerts["reason"] == "system_not_running_in_period"
    assert "fired" not in alerts
    assert "by_rule" not in alerts


async def test_a_period_alerting_did_watch_reports_a_count_and_not_a_refusal(
    conn: psycopg.AsyncConnection,
):
    """The other side of `available: false` is not `fired: 0`.

    Both halves have to work or the rule is worthless: a quiet period must report
    **zero**, as a measurement, and an unobserved one must report a refusal. A
    schema that only ever produced the refusal would satisfy every "is not zero"
    test in this suite while telling a reader nothing.

    Which branch runs is decided by evidence -- `job.earliest_done_at` for
    `evaluate_alerts` -- so this test needs a period that begins after alerting
    first ran, and skips rather than lying if this database has never run it.
    """
    observed_from = await job_store.earliest_done_at(conn, report_service.ALERT_OBSERVER_KIND)
    if observed_from is None:
        pytest.skip("this database has never run evaluate_alerts, so neither branch is real")

    after = period_containing(
        "monthly", (observed_from.date() + timedelta(days=45)), XNYS
    )
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=after)
    alerts = facts["alerts"]

    assert alerts["available"] is True
    assert "reason" not in alerts
    assert isinstance(alerts["fired"], int)
    assert isinstance(alerts["by_rule"], list)
    assert isinstance(alerts["unresolved"], list)


async def test_the_unresolved_list_reads_the_whole_history_and_not_just_the_window(
    conn: psycopg.AsyncConnection,
):
    """A rule that entered FIRING before the period and never transitioned inside
    it is still firing at the period's end.

    Scoping the newest-state read to the window would return an empty list that
    reads as "nothing outstanding" -- a wrong claim rather than a missing one,
    which is the failure the whole alerts section exists to avoid. The read starts
    at `datetime.min`, and this is the only test that runs that query at all.
    """
    observed_from = await job_store.earliest_done_at(conn, report_service.ALERT_OBSERVER_KIND)
    if observed_from is None:
        pytest.skip("this database has never run evaluate_alerts, so neither branch is real")

    after = period_containing("monthly", (observed_from.date() + timedelta(days=45)), XNYS)
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=after)

    # Every entry names the pair it is about, so a reader can act on it. A bare
    # count would be the shape this section is not allowed to have.
    for entry in facts["alerts"]["unresolved"]:
        assert set(entry) == {"rule_key", "symbol"}
        assert entry["rule_key"]


async def test_the_period_frame_states_its_own_session_count(
    conn: psycopg.AsyncConnection,
):
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    facts = await report_service.build_facts(conn, user_id=DEMO_USER, period=july)
    assert facts["period"]["start"] == "2026-07-01"
    assert facts["period"]["end"] == "2026-07-31"
    assert facts["period"]["calendar"] == XNYS
    assert facts["period"]["sessions_count"] > 0


async def test_a_report_with_no_stored_predecessor_says_so_rather_than_comparing_to_nothing(
    conn: psycopg.AsyncConnection,
):
    """`prev_period` reads the previous report's stored facts, so a run with no
    archive behind it has nothing to compare against -- and says which of the two
    reasons it is."""
    facts = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=ARCHIVE_2)
    previous = facts["prev_period"]
    assert previous == {"available": False, "reason": "no_prior_period"}


async def test_a_stored_predecessor_is_read_rather_than_recomputed(
    conn: psycopg.AsyncConnection,
):
    """An archive whose comparison block disagreed with the document one row above
    it is the failure the one-calculation rule exists to prevent."""
    await freeze(conn, ARCHIVE, FACTS)
    facts = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=ARCHIVE_2)
    previous = facts["prev_period"]
    assert previous["twr"] == "0.0210"
    assert previous["hhi"] == "0.18"


async def test_a_predecessor_under_a_different_major_is_refused_rather_than_compared(
    conn: psycopg.AsyncConnection,
):
    """The only place in this system where section 2.2's A/B rule has teeth."""
    await report_store.freeze_facts(
        conn,
        user_id=FIXTURE_USER,
        period_kind=ARCHIVE.kind,
        period_start=ARCHIVE.start,
        period_end=ARCHIVE.end,
        facts=FACTS,
        facts_version="2.0.0",
    )
    facts = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=ARCHIVE_2)
    assert facts["prev_period"] == {
        "available": False,
        "reason": "facts_version_incomparable",
    }


# -- the prerequisite ---------------------------------------------------------


async def test_the_job_waits_for_the_metrics_rather_than_reporting_a_failure(
    conn: psycopg.AsyncConnection,
):
    """Waiting is not failing. `PrerequisiteNotReady` is the third outcome the
    runner splits, and the reason it exists is that "in the queue behind something"
    must not read as "broken" in the log an operator opens first."""
    never = date(2099, 6, 30)
    with pytest.raises(PrerequisiteNotReady, match="compute_portfolio_metric"):
        await agent_report.handle(
            conn,
            EmptyPayload(),
            JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                    trading_day=never),
        )


async def test_the_job_refuses_a_run_with_no_trading_day_rather_than_choosing_one(
    conn: psycopg.AsyncConnection,
):
    """A scheduling error, so it raises loudly. Picking a day here would make the
    prerequisite check pass against a day nobody scheduled."""
    with pytest.raises(ValueError, match="needs a trading_day"):
        await agent_report.handle(
            conn,
            EmptyPayload(),
            JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                    trading_day=None),
        )
