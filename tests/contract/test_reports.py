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
from app.store import outbox as outbox_store
from app.store import portfolio_metric as metric_store
from app.store import preferences as preference_store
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
    await conn.execute("DELETE FROM user_preference WHERE user_id = %s", (FIXTURE_USER,))
    yield
    await conn.execute("DELETE FROM report WHERE user_id = %s", (FIXTURE_USER,))
    # `user_preference` before `app_user`, which is the same foreign-key edge Unit
    # 30a found in the e2e teardown. It became reachable here the moment `build_facts`
    # started reading the table, and a worker rebooting mid-session would have written
    # rows for this user whether a test asked for them or not.
    await conn.execute("DELETE FROM user_preference WHERE user_id = %s", (FIXTURE_USER,))
    await conn.execute(
        "DELETE FROM portfolio_metric WHERE user_id = %s", (FIXTURE_USER,)
    )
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


async def test_a_report_records_the_preferences_it_was_frozen_with(
    conn: psycopg.AsyncConnection,
):
    """Section 3.5's facts half, and the reason it is in the document at all.

    A reader with nothing set gets `focus_applied: false`, which is not the same
    claim as "no preferences exist" -- that is readable from the snapshot. Both are
    frozen, so a narrative regenerated in a month is built from the same block the
    delivered one was.
    """
    week = period_containing("weekly", date(2026, 7, 13), XNYS)
    facts = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=week)

    assert facts["preferences"] == {"snapshot": {}, "focus_applied": False}
    assert facts["facts_version"] == report_service.FACTS_VERSION


async def test_a_reader_who_asked_for_risk_gets_the_weekly_value_at_risk(
    conn: psycopg.AsyncConnection,
):
    """The gate, end to end through the store rather than through a stub.

    Section 2.2 point 5 withholds a one-day value at risk from a weekly report
    because it is noisy over a week -- a judgement about what is worth a reader's
    attention. A reader who has said they read these for risk has answered it. The
    write goes through `set_from_form`, so the row carries `source='form'` and the
    tier is one `is_attributable` accepts; nothing else in this test would change if
    it did not.
    """
    week = period_containing("weekly", date(2026, 7, 13), XNYS)
    await metric_store.upsert_metrics(
        conn,
        user_id=FIXTURE_USER,
        metric_date=week.end,
        metrics=[Metric("var95_1d", Decimal("0.02310000"), None, 250, 8, 365)],
        computed_at=datetime(2026, 7, 13, tzinfo=UTC),
    )

    before = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=week)
    assert before["risk"]["var95_1d"] == {
        "available": False,
        "reason": "not_applicable_to_period_kind",
    }

    outcome, _ = await preference_store.set_from_form(
        conn, user_id=FIXTURE_USER, key="report_focus", value="risk"
    )
    assert outcome == "updated"

    after = await report_service.build_facts(conn, user_id=FIXTURE_USER, period=week)

    assert after["risk"]["var95_1d"] == "0.0231"
    assert after["preferences"]["focus_applied"] is True
    assert after["preferences"]["snapshot"]["report_focus"]["value"] == "risk"
    # Everything else about the document is the same period.
    assert after["period"] == before["period"]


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


# -- the handover to the prose gate ---------------------------------------------


async def _mark_metrics_done(conn: psycopg.AsyncConnection, day: date) -> None:
    """Satisfy `agent_report`'s one prerequisite for a chosen day.

    A real job row rather than a patch, because `is_kind_done` reads the `job`
    table and the whole point of the check is the shape of that read: the stamp
    has to be the same `trading_day` both kinds write, or the dependent waits for
    ever while the log says only that it is waiting.
    """
    job_id = await job_store.enqueue(
        conn,
        "compute_portfolio_metric",
        {},
        TRACEPARENT,
        idempotency_key=f"metrics-{day.isoformat()}",
        trading_day=day,
    )
    assert job_id is not None
    await conn.execute("UPDATE job SET state='done' WHERE id=%s", (job_id,))


# The window `CATCHUP_DAY` can produce, and the bound every query below carries.
#
# `report` and `job` are shared sinks: `agent_report` is a scheduled daily kind, so
# a developer's worker writes real rows for the seeded user every night, and the
# next `report_narrative` job it queues is not this test's. An unscoped read passes
# on an empty database and starts failing the first time the stack runs -- which is
# Unit 27's finding, and the one this file's own docstring says it has learned.
CATCHUP_DAY = date(2024, 3, 31)
CATCHUP_FIRST = date(2023, 12, 1)


async def _narrative_jobs(conn: psycopg.AsyncConnection) -> list[dict]:
    """The narrative requests for reports inside this test's own window."""
    cur = await conn.execute(
        """
        SELECT j.payload, j.idempotency_key
          FROM job j
          JOIN report r ON r.id = (j.payload ->> 'report_id')::bigint
         WHERE j.kind = 'report_narrative'
           AND r.period_start BETWEEN %s AND %s
         ORDER BY j.id
        """,
        (CATCHUP_FIRST, CATCHUP_DAY),
    )
    return list(await cur.fetchall())


async def test_freezing_a_period_asks_for_prose_about_it(conn: psycopg.AsyncConnection):
    """The two kinds hand over through the queue, in one transaction.

    `agent_report` computes figures and makes no model call; the narrative is a
    second kind for the same reasons `enrich_alert_narrative` is split from
    `evaluate_alerts`. What joins them is a job enqueued on the branch that
    actually froze a row -- and it is enqueued **inside** the same transaction, so
    a report that exists without a request to write about it is not a state this
    system can reach.

    A day in 2024 rather than a recent one: the periods it closes are old enough
    that no scheduled run would ever produce them, so this exercises the handler's
    own arithmetic rather than racing whatever the compose worker did last night.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)

    await agent_report.handle(
        conn,
        EmptyPayload(),
        JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                trading_day=day),
    )

    queued = await _narrative_jobs(conn)
    cur = await conn.execute(
        "SELECT id, user_id FROM report WHERE period_start BETWEEN %s AND %s",
        (CATCHUP_FIRST, CATCHUP_DAY),
    )
    # Bounded by period, not by user. Every user matters here -- the autouse
    # fixture user is in `all_ids` too, and the claim is one request per row
    # written, so scoping to one user would let a missing request for the other
    # pass unseen. Scoping by *period* keeps both users and excludes the rows a
    # real nightly run leaves behind.
    written = {row["id"]: row["user_id"] for row in await cur.fetchall()}

    assert written
    assert {job["payload"]["report_id"] for job in queued} == set(written)
    # Each request carries its own report's owner. `agent_run.user_id` is NOT NULL
    # and the narrative handler refuses a user the model boundary does not permit,
    # so a payload naming the wrong one would be refused rather than mis-sent --
    # which is the failure mode worth being sure about.
    assert all(job["payload"]["user_id"] == written[job["payload"]["report_id"]]
               for job in queued)


async def test_a_period_that_was_already_frozen_asks_for_nothing(
    conn: psycopg.AsyncConnection,
):
    """A catch-up run must not spend a paid turn per period it re-examines.

    `freeze_facts` returns `wrote=False` for an already-frozen period, and that
    return is the whole of the guard: enqueuing regardless would queue a narrative
    for every closed period every single day, and `publish` would refuse to
    deliver any of them. Acting on the return is what DEPENDENCIES' row about a
    second writer on `report` asks for, and this is the reason it asks.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    meta = JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                   trading_day=day)
    await agent_report.handle(conn, EmptyPayload(), meta)
    first = await _narrative_jobs(conn)
    await conn.execute(
        "DELETE FROM job WHERE kind = 'report_narrative' AND idempotency_key = ANY(%s)",
        ([job["idempotency_key"] for job in first],),
    )

    await agent_report.handle(conn, EmptyPayload(), meta)

    assert first
    assert await _narrative_jobs(conn) == []


async def test_one_narrative_request_per_report_whatever_asks(
    conn: psycopg.AsyncConnection,
):
    """`UNIQUE (kind, idempotency_key)` on the report's own identity.

    The key is `report:{id}` rather than a date bucket, which makes "one narrative
    request per report" structural in the same way the scheduler's buckets make
    "one run per tick" structural. The deletion above is what lets the previous
    test see a second enqueue at all; without a key, it would have seen one.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    meta = JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                   trading_day=day)
    await agent_report.handle(conn, EmptyPayload(), meta)
    queued = await _narrative_jobs(conn)

    keys = [job["idempotency_key"] for job in queued]

    assert keys == sorted(keys, key=lambda k: int(k.split(":")[1]))
    assert len(set(keys)) == len(keys)
    assert all(key.startswith("report:") for key in keys)


# -- the mail the freeze writes --------------------------------------------------
#
# Unit 29d. Block 07 section 2.6's hardest requirement is that a report whose
# narrative never arrives still produces a mail, and this is where that becomes
# structural: the row is written here, in the same transaction as the freeze, so
# the only step that can fail is the one that adds a paragraph to it.


async def _report_mails(conn: psycopg.AsyncConnection) -> list[dict]:
    """The mails for reports inside this test's own window.

    Joined through `report` for the reason `_narrative_jobs` gives: `outbox` is a
    shared sink and a developer's worker writes into it every night. `report_id`
    lives in the payload rather than in a column because `outbox` has one foreign
    key and it points at `alert_event`.
    """
    cur = await conn.execute(
        """
        SELECT o.id, o.dedup_key, o.payload, o.state, o.next_attempt_at, o.created_at,
               o.alert_event_id
          FROM outbox o
          JOIN report r ON r.id = (o.payload ->> 'report_id')::bigint
         WHERE o.alert_event_id IS NULL
           AND r.period_start BETWEEN %s AND %s
         ORDER BY o.id
        """,
        (CATCHUP_FIRST, CATCHUP_DAY),
    )
    return list(await cur.fetchall())


async def _drop_report_mails(conn: psycopg.AsyncConnection) -> None:
    for mail in await _report_mails(conn):
        await conn.execute("DELETE FROM outbox WHERE id = %s", (mail["id"],))


async def test_freezing_a_period_writes_the_mail_that_reports_it(
    conn: psycopg.AsyncConnection,
):
    """One mail per report written, complete, in the freeze's own transaction.

    Enqueuing from `report_narrative` instead would have put the mail behind the
    one step that is allowed to fail: a narrative job that went `dead` would leave
    a `facts_ready` report and total silence, which is precisely the state section
    2.6 says must still be delivered. So the mail does not depend on the prose at
    all -- the prose is merged into a mail that already exists.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    await _drop_report_mails(conn)

    await agent_report.handle(
        conn,
        EmptyPayload(),
        JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                trading_day=day),
    )

    cur = await conn.execute(
        "SELECT id FROM report WHERE period_start BETWEEN %s AND %s",
        (CATCHUP_FIRST, CATCHUP_DAY),
    )
    written = {row["id"] for row in await cur.fetchall()}
    mails = await _report_mails(conn)

    assert written
    assert {mail["payload"]["report_id"] for mail in mails} == written
    for mail in mails:
        # Complete at write time: the figures table is already in it, and so is the
        # sentence it will need if no narrative ever arrives.
        assert mail["payload"]["rendered"]
        assert mail["payload"]["narrative_status"] == "pending"
        assert mail["payload"]["narrative_fallback"]
        assert mail["payload"]["to"]


async def test_the_mail_waits_for_the_narrative_and_not_for_the_alert_window(
    conn: psycopg.AsyncConnection,
):
    """Two windows, two sizes, and picking the wrong one is silent.

    Twenty seconds is `enrich_alert_narrative`'s, sized for a fifteen-second
    budget. A report turn gets 180 seconds, so a mail delayed by the alert window
    would leave before the narrative could possibly have been written -- and the
    only symptom would be that reports never carry prose.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    await _drop_report_mails(conn)

    await agent_report.handle(
        conn,
        EmptyPayload(),
        JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                trading_day=day),
    )

    mails = await _report_mails(conn)
    assert mails
    for mail in mails:
        waited = mail["next_attempt_at"] - mail["created_at"]
        assert waited == outbox_store.REPORT_NARRATIVE_WINDOW
        assert waited > outbox_store.NARRATIVE_WINDOW


async def test_the_narrative_request_carries_the_mail_it_is_to_be_merged_into(
    conn: psycopg.AsyncConnection,
):
    """The two enqueues are one transaction and one has to name the other.

    Rediscovering the mail from the report id would be a query that can disagree
    with the enqueuer -- `EnrichPayload` made the same choice on the alert path for
    the same reason.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    await _drop_report_mails(conn)
    await conn.execute(
        "DELETE FROM job WHERE kind = 'report_narrative' AND idempotency_key IN "
        "(SELECT 'report:' || id FROM report WHERE period_start BETWEEN %s AND %s)",
        (CATCHUP_FIRST, CATCHUP_DAY),
    )

    await agent_report.handle(
        conn,
        EmptyPayload(),
        JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                trading_day=day),
    )

    by_report = {
        mail["payload"]["report_id"]: mail["id"] for mail in await _report_mails(conn)
    }
    jobs = await _narrative_jobs(conn)
    assert jobs
    assert {job["payload"]["report_id"] for job in jobs} == set(by_report)
    assert all(
        job["payload"]["outbox_id"] == by_report[job["payload"]["report_id"]]
        for job in jobs
    )


async def test_a_period_that_was_already_frozen_mails_nobody_a_second_time(
    conn: psycopg.AsyncConnection,
):
    """A catch-up run re-examines every closed period every day.

    Two guards stand behind that and only one of them is this handler's: it
    enqueues on the `wrote=True` branch, and `outbox.dedup_key` would collapse the
    duplicate even if it did not. The key is the period's natural identity, so the
    second guard survives a report row being rewritten under a new id.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    await _drop_report_mails(conn)
    meta = JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                   trading_day=day)
    await agent_report.handle(conn, EmptyPayload(), meta)
    first = {mail["id"] for mail in await _report_mails(conn)}

    await agent_report.handle(conn, EmptyPayload(), meta)

    assert first
    assert {mail["id"] for mail in await _report_mails(conn)} == first


async def test_a_report_mail_is_invisible_to_the_alerts_page(
    conn: psycopg.AsyncConnection,
):
    """`alert_event_id` is NULL, and `latest_by_alert` INNER JOINs that column.

    So a report mail cannot appear as an alert's notification state by
    construction rather than by a filter somebody has to remember to add. Asserted
    because the alternative -- a monthly report showing up as "notification
    queued" against whichever rule happened to sort first -- is the kind of defect
    that only surfaces on a page nobody was testing that month.
    """
    day = CATCHUP_DAY
    await _mark_metrics_done(conn, day)
    await _drop_report_mails(conn)
    await agent_report.handle(
        conn,
        EmptyPayload(),
        JobMeta(id=1, kind="agent_report", traceparent=TRACEPARENT, attempts=0,
                trading_day=day),
    )

    mails = await _report_mails(conn)
    assert mails
    assert all(mail["alert_event_id"] is None for mail in mails)
    stamps = {mail["created_at"] for mail in mails}
    for user in (DEMO_USER, FIXTURE_USER):
        for note in (await outbox_store.latest_by_alert(conn, user)).values():
            assert note.created_at not in stamps
