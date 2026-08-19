"""market_clock, driven by the shared session table.

The table in `tests/session_cases.py` is the specification; this drives it
through the module, and `tests/unit/test_calendar_data.py` drives the same cases
against the raw capture. Two readings of one answer, which is the arrangement
`tests/ordering_cases.py` established and the only thing that keeps a resolver
and the data it resolves from drifting apart.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from app.domain import market_clock
from tests.session_cases import CASES, COVERAGE_CASES

CASE_IDS = [case[0] for case in CASES]
COVERAGE_IDS = [case[0] for case in COVERAGE_CASES]


def _expected(day: date, bounds: tuple[tuple[str, str], ...]) -> tuple[market_clock.Session, ...]:
    midnight = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    built = []
    for start_text, end_text in bounds:
        offsets = []
        for text in (start_text, end_text):
            hours, _, minutes = text.partition(":")
            offsets.append(timedelta(minutes=int(hours) * 60 + int(minutes)))
        built.append(market_clock.Session(midnight + offsets[0], midnight + offsets[1]))
    return tuple(built)


# -- the table ---------------------------------------------------------------


@pytest.mark.parametrize(("label", "exchange", "day", "bounds"), CASES, ids=CASE_IDS)
def test_sessions_match_the_case_table(
    label: str, exchange: str, day: date, bounds: tuple[tuple[str, str], ...]
):
    assert market_clock.sessions(exchange, day) == _expected(day, bounds)


@pytest.mark.parametrize(("label", "exchange", "day", "expected"), COVERAGE_CASES, ids=COVERAGE_IDS)
def test_coverage_matches_the_case_table(label: str, exchange: str, day: date, expected: str):
    assert market_clock.covers(exchange, day) == expected


def test_the_tokens_are_the_strings_the_case_table_names():
    """The table holds literals so that a test which must not import this module
    can still read it. That only works while the literals and the constants
    agree, and nothing else would notice if they stopped."""
    assert market_clock.COVERED == "covered"
    assert market_clock.NO_CALENDAR_FOR_EXCHANGE == "no_calendar_for_exchange"
    assert market_clock.BEFORE_VALID_FROM == "before_valid_from"
    assert market_clock.BEYOND_VALID_THROUGH == "beyond_valid_through"


def test_every_coverage_token_is_reachable_from_the_case_table():
    """A token no case produces is a refusal nobody has ever seen happen.

    Asserted in both directions on purpose: a token added to the closed set
    without a case that reaches it is a branch with no test, and a case
    expecting a token outside the set is a typo that would otherwise pass.
    """
    seen = {case[3] for case in COVERAGE_CASES}
    assert seen == set(market_clock.CALENDAR_COVERAGE)


# -- refusals ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "exchange", "day", "expected"),
    [case for case in COVERAGE_CASES if case[3] != "covered"],
    ids=[case[0] for case in COVERAGE_CASES if case[3] != "covered"],
)
def test_sessions_refuses_rather_than_answering_empty(
    label: str, exchange: str, day: date, expected: str
):
    """The whole reason `sessions()` raises instead of returning ().

    An empty tuple already means "covered and shut". Reusing it for "cannot say"
    would make a venue nobody captured indistinguishable from a public holiday,
    and the two send a reader to entirely different places.
    """
    with pytest.raises(market_clock.CalendarUnavailable) as caught:
        market_clock.sessions(exchange, day)
    assert caught.value.coverage == expected
    assert caught.value.exchange == exchange
    assert caught.value.day == day


def test_a_shut_day_answers_empty_rather_than_refusing():
    """The other half of the pair above, and the one that would break silently."""
    assert market_clock.sessions("XNYS", date(2026, 1, 1)) == ()
    assert market_clock.covers("XNYS", date(2026, 1, 1)) == market_clock.COVERED


def test_a_naive_datetime_is_refused():
    with pytest.raises(ValueError, match="aware"):
        market_clock.session_containing("XNYS", datetime(2026, 1, 5, 15, 0))


# -- the half-open convention ------------------------------------------------


def test_the_open_instant_is_inside_the_session_and_the_close_instant_is_not():
    """Half-open, matching the minute-bar range predicate.

    Tested on both sides because a threshold tested on one side is a constant.
    The close instant matters more than it looks: on a venue with a lunch break
    the other convention would put one instant in two sessions.
    """
    day = date(2026, 1, 5)
    assert market_clock.session_containing("XNYS", datetime(2026, 1, 5, 14, 30, tzinfo=UTC))
    assert market_clock.session_containing("XNYS", datetime(2026, 1, 5, 20, 59, tzinfo=UTC))
    assert market_clock.session_containing("XNYS", datetime(2026, 1, 5, 21, 0, tzinfo=UTC)) is None
    assert market_clock.session_containing("XNYS", datetime(2026, 1, 5, 14, 29, tzinfo=UTC)) is None
    assert len(market_clock.sessions("XNYS", day)) == 1


def test_the_lunch_break_is_not_a_session():
    """The multi-session requirement, asked the way a caller asks it.

    Shanghai on an ordinary day trades 01:30-03:30 and 05:00-07:00 UTC. An hour
    in between is not trading, and a module that returned one 01:30-07:00 stretch
    would answer every one of these except this one.
    """
    inside_morning = datetime(2026, 8, 18, 3, 0, tzinfo=UTC)
    inside_break = datetime(2026, 8, 18, 4, 0, tzinfo=UTC)
    inside_afternoon = datetime(2026, 8, 18, 6, 0, tzinfo=UTC)

    morning = market_clock.session_containing("XSHG", inside_morning)
    afternoon = market_clock.session_containing("XSHG", inside_afternoon)

    assert morning is not None
    assert afternoon is not None
    assert market_clock.session_containing("XSHG", inside_break) is None
    assert morning != afternoon


def test_a_moment_in_another_offset_is_normalised_before_the_day_is_taken():
    """08:30 on the 19th in Tokyo is 23:30 on the 18th in UTC, and the session
    lookup keys off the UTC date. Reading `.date()` off the caller's own offset
    would ask for the wrong day -- the same normalisation `ingest_poll.yesterday`
    does and `services/alerts` did not."""
    tokyo = timezone(timedelta(hours=9))
    late_in_tokyo = datetime(2026, 8, 19, 8, 30, tzinfo=tokyo)
    # 2026-08-18 23:30Z: crypto is open, and the session is the 18th's.
    found = market_clock.session_containing("CRYPTO", late_in_tokyo)
    assert found is not None
    assert found.start == datetime(2026, 8, 18, 0, 0, tzinfo=UTC)


# -- continuity --------------------------------------------------------------


def test_a_continuous_venue_is_answered_by_rule_and_is_not_in_the_capture():
    """`CRYPTO` has no row and must not get one: its session ends at 24:00, which
    is the next date, so it cannot be stored as minutes inside one UTC day."""
    from app.domain import calendar_data

    assert market_clock.is_continuous("CRYPTO")
    assert not market_clock.is_continuous("XNYS")
    assert "CRYPTO" not in calendar_data.SESSIONS
    assert "CRYPTO" not in calendar_data.VALID_THROUGH


def test_a_continuous_session_runs_to_the_next_midnight_and_never_leaves_a_gap():
    """The reason it is a rule and not a row. Every instant of the UTC day is
    inside the session, including both edges of midnight, which a '00:00-23:59'
    row would have left a one-minute hole at."""
    day = date(2026, 8, 18)
    (session,) = market_clock.sessions("CRYPTO", day)
    assert session.start == datetime(2026, 8, 18, 0, 0, tzinfo=UTC)
    assert session.end == datetime(2026, 8, 19, 0, 0, tzinfo=UTC)
    assert session.contains(datetime(2026, 8, 18, 23, 59, 59, tzinfo=UTC))
    assert session.contains(datetime(2026, 8, 18, 0, 0, tzinfo=UTC))
    assert not session.contains(session.end)


# -- the Session value -------------------------------------------------------


def test_a_session_refuses_a_naive_bound():
    naive = datetime(2026, 1, 5, 14, 30)
    aware = datetime(2026, 1, 5, 21, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="timezone-aware"):
        market_clock.Session(naive, aware)


def test_a_session_refuses_to_be_empty_or_reversed():
    start = datetime(2026, 1, 5, 14, 30, tzinfo=UTC)
    with pytest.raises(ValueError, match="strictly before"):
        market_clock.Session(start, start)
    with pytest.raises(ValueError, match="strictly before"):
        market_clock.Session(start, start - timedelta(hours=1))


@pytest.mark.parametrize(("label", "exchange", "day", "bounds"), CASES, ids=CASE_IDS)
def test_sessions_come_back_ordered_and_disjoint(
    label: str, exchange: str, day: date, bounds: tuple[tuple[str, str], ...]
):
    found = market_clock.sessions(exchange, day)
    for earlier, later in zip(found, found[1:], strict=False):
        assert earlier.end < later.start, f"{exchange} {day}: sessions touch or overlap"
