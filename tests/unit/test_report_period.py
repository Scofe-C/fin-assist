"""Report periods: Gregorian bounds, and what "closed" means.

The claim this file is really about is that `period_start` cannot move. It is a
component of `report`'s unique key, so a definition that depended on the captured
calendar would let a re-capture admit a second document for the same July -- and
two documents claiming one period, with no rule for which one a reader was sent,
is the failure the archive exists to prevent.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.domain import market_clock
from app.domain.report_period import (
    PERIOD_CALENDAR,
    PERIOD_KINDS,
    Period,
    UnknownReportingCalendar,
    calendar_for,
    period_containing,
    periods_closed_on,
    previous_period,
    sessions_count,
    sessions_in,
)

XNYS = "XNYS"


def test_a_monthly_period_is_the_natural_month():
    period = period_containing("monthly", date(2026, 7, 15), XNYS)
    assert (period.start, period.end) == (date(2026, 7, 1), date(2026, 7, 31))


def test_a_weekly_period_runs_monday_to_sunday():
    period = period_containing("weekly", date(2026, 8, 21), XNYS)
    assert (period.start, period.end) == (date(2026, 8, 17), date(2026, 8, 23))
    assert period.start.isoweekday() == 1
    assert period.end.isoweekday() == 7


def test_a_period_start_does_not_depend_on_the_captured_calendar():
    """The unique-key argument, asserted rather than trusted.

    A holiday-shortened week must produce the same `period_start` as a full one,
    because the bound is the Monday and not the first session. Independence from
    the capture is what keeps `UNIQUE (user_id, period_kind, period_start)` a real
    constraint after `capture_exchange_calendar.py` is next re-run.
    """
    # The week of US Independence Day 2026: July 3rd is the observed holiday, so
    # the trading week is short. The Gregorian bound does not care.
    holiday_week = period_containing("weekly", date(2026, 7, 2), XNYS)
    ordinary_week = period_containing("weekly", date(2026, 8, 20), XNYS)
    assert holiday_week.start.isoweekday() == ordinary_week.start.isoweekday() == 1
    assert not market_clock.sessions(XNYS, date(2026, 7, 3))
    assert holiday_week.start == date(2026, 6, 29)


def test_the_module_reads_no_calendar_data_to_place_a_period():
    """The same claim, checked structurally rather than by example.

    `sessions_in` is the one function here allowed to touch the capture, and
    `sessions_count` is its length. If a boundary function ever starts consulting
    the calendar, this fails -- which is the point, because the failure mode
    otherwise is silent and only shows up as a duplicate row months later.
    """
    source = Path("app/domain/report_period.py").read_text(encoding="utf-8")
    body = source[source.index("def period_containing(") : source.index("def sessions_in(")]
    assert "market_clock" not in body
    assert "calendar_data" not in body


def test_the_kinds_match_the_check_constraint_in_migration_008():
    """Two spellings of one decision, and a test rather than a hope.

    `domain/types.TXN_KINDS` has the same arrangement with `txn`'s CHECK for the
    same reason: a migration is not importable, so the only way to keep the pure
    layer honest about the database is to read the DDL and compare.
    """
    ddl = Path("migrations/versions/008_reports.py").read_text(encoding="utf-8")
    match = re.search(r"period_kind IN \(([^)]*)\)", ddl)
    assert match is not None
    assert set(re.findall(r"'(\w+)'", match.group(1))) == set(PERIOD_KINDS)


# -- closing --------------------------------------------------------------


def test_a_period_is_closed_only_once_its_last_day_has_passed():
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    assert not july.closed_by(date(2026, 7, 30))
    assert july.closed_by(date(2026, 7, 31))
    assert july.closed_by(date(2026, 8, 1))


def test_a_month_end_that_is_also_a_week_end_closes_both():
    """No branch produces this; it falls out of one comparison per period.

    2026-05-31 is a Sunday and the last day of May, so a run on that day owes a
    weekly report and a monthly one.
    """
    closed = periods_closed_on(date(2026, 5, 31), XNYS, limit=1)
    assert {period.kind for period in closed} == {"weekly", "monthly"}
    assert all(period.end == date(2026, 5, 31) for period in closed)


def test_a_catch_up_run_is_bounded_and_oldest_first():
    """Oldest first because each report reads the previous one's stored facts.

    Newest-first would leave every report in the run reporting `no_prior_period`,
    which reads as missing history rather than as an ordering mistake.
    """
    closed = periods_closed_on(date(2026, 8, 20), XNYS, limit=3)
    assert len(closed) == 3 * len(PERIOD_KINDS)
    starts = [period.start for period in closed]
    assert starts == sorted(starts)


def test_a_long_outage_does_not_regenerate_a_quarter():
    closed = periods_closed_on(date(2026, 8, 20), XNYS, limit=1)
    assert len(closed) == len(PERIOD_KINDS)


def test_the_period_before_january_is_december_of_the_year_before():
    """Stepping a day back rather than subtracting a month, which dates cannot do."""
    january = period_containing("monthly", date(2026, 1, 10), XNYS)
    assert previous_period(january).start == date(2025, 12, 1)
    assert previous_period(january).end == date(2025, 12, 31)


def test_the_period_before_a_thirty_first_is_a_short_month():
    march = period_containing("monthly", date(2026, 3, 31), XNYS)
    february = previous_period(march)
    assert (february.start, february.end) == (date(2026, 2, 1), date(2026, 2, 28))


# -- sessions, the one thing that does read the capture -------------------


def test_the_session_count_is_the_auditable_figure_and_not_the_span():
    """Counted two ways, and they must agree.

    `sessions_count` is the length of `sessions_in`, which walks the period asking
    `market_clock.sessions`; `sessions_between` is an independent counter written
    for the staleness rules. One implementation would have made this test
    tautological, so keeping the second counter is what gives it anything to check.
    """
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    count = sessions_count(july)
    assert count == market_clock.sessions_between(XNYS, date(2026, 7, 1), date(2026, 8, 1))
    assert count < (july.end - july.start).days + 1
    assert len(sessions_in(july)) == count
    assert all(july.contains(day) for day in sessions_in(july))


def test_a_period_past_the_capture_horizon_refuses_rather_than_guessing():
    """The frame every other number hangs off, so an unauditable one writes nothing."""
    beyond = period_containing("monthly", date(2028, 1, 15), XNYS)
    with pytest.raises(market_clock.CalendarUnavailable):
        sessions_count(beyond)


# -- the calendar map -----------------------------------------------------


def test_a_base_currency_with_no_decided_calendar_refuses():
    assert calendar_for("USD") == XNYS
    with pytest.raises(UnknownReportingCalendar, match="EUR"):
        calendar_for("EUR")


def test_every_mapped_calendar_is_one_the_capture_covers():
    """A map entry pointing at a venue nobody captured would fail at `sessions_count`
    rather than here, one layer away from the line that is wrong."""
    for exchange in PERIOD_CALENDAR.values():
        assert market_clock.covers(exchange, date(2026, 7, 1)) == market_clock.COVERED


def test_a_period_refuses_a_kind_the_table_would_not_accept():
    with pytest.raises(ValueError, match="unknown period kind"):
        Period("quarterly", date(2026, 7, 1), date(2026, 9, 30), XNYS)


def test_a_period_refuses_to_end_before_it_starts():
    with pytest.raises(ValueError, match="ends after it starts"):
        Period("monthly", date(2026, 7, 31), date(2026, 7, 1), XNYS)


def test_a_period_contains_its_own_bounds():
    july = period_containing("monthly", date(2026, 7, 15), XNYS)
    assert july.contains(july.start)
    assert july.contains(july.end)
    assert not july.contains(july.start - timedelta(days=1))
    assert not july.contains(july.end + timedelta(days=1))
