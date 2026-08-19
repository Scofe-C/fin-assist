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
from tests.session_cases import CASES, COUNT_CASES, COVERAGE_CASES, SETTLED_CASES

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
    would ask for the wrong day -- the same normalisation `ingest_poll.settled_utc_day`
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


# -- the trading day ---------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "exchange", "moment", "expected"),
    [
        # 01:00Z is 21:00 the previous evening in New York, which
        # `docs/blocks/02-database.md` says belongs to that session's day.
        (
            "after the close, before midnight ET",
            "XNYS",
            datetime(2026, 8, 19, 1, 0),
            date(2026, 8, 18),
        ),
        ("the morning before the open", "XNYS", datetime(2026, 8, 19, 10, 0), date(2026, 8, 18)),
        ("after the open", "XNYS", datetime(2026, 8, 19, 14, 0), date(2026, 8, 19)),
        ("a Sunday walks back to Friday", "XNYS", datetime(2026, 8, 16, 12, 0), date(2026, 8, 14)),
        # Eleven calendar days shut. Any guess at a maximum-closure bound would
        # have been shorter than this, which is why the walk is bounded by the
        # capture instead.
        (
            "across the Spring Festival closure",
            "XSHG",
            datetime(2026, 2, 23, 12, 0),
            date(2026, 2, 13),
        ),
        (
            "a continuous venue is just the UTC date",
            "CRYPTO",
            datetime(2026, 8, 19, 1, 0),
            date(2026, 8, 19),
        ),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_the_trading_day_is_the_last_one_whose_session_has_opened(
    label: str, exchange: str, moment: datetime, expected: date
):
    assert market_clock.trading_day_of(exchange, moment.replace(tzinfo=UTC)) == expected


def test_the_trading_day_never_goes_backwards():
    """The property the daily mail cap depends on.

    `alert_engine` rolls the day over on `reading.trading_day !=
    status.trading_day` and zeroes `fire_count_today`, so a definition that ever
    decreased would reset the cap twice in one day and let a second mail out.

    Walked hour by hour across a fortnight that contains a weekend, a US
    holiday, the DST transition and an ordinary session boundary -- the four
    shapes that could each make it step back.
    """
    for exchange in ("XNYS", "XSHG", "CRYPTO"):
        for start in (datetime(2026, 3, 1, tzinfo=UTC), datetime(2025, 12, 22, tzinfo=UTC)):
            seen = None
            for hour in range(24 * 14):
                day = market_clock.trading_day_of(exchange, start + timedelta(hours=hour))
                if seen is not None:
                    assert day >= seen, f"{exchange} stepped back at hour {hour}"
                seen = day


def test_walking_off_the_start_of_the_capture_refuses_rather_than_guessing():
    """The walk is bounded by `valid_from`, not by a maximum-closure constant --
    the longest real gap in the captured data is 11 days, and any guess would
    have been seven. Running past the start says so instead of returning the
    oldest day it happened to touch."""
    with pytest.raises(market_clock.CalendarUnavailable) as caught:
        market_clock.trading_day_of("XNYS", datetime(2019, 1, 2, 12, 0, tzinfo=UTC))
    assert caught.value.coverage == market_clock.BEFORE_VALID_FROM


def test_the_trading_day_refuses_a_naive_datetime():
    with pytest.raises(ValueError, match="aware"):
        market_clock.trading_day_of("XNYS", datetime(2026, 8, 19, 14, 0))


# -- counting ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "exchange", "start", "end", "expected"),
    COUNT_CASES,
    ids=[case[0] for case in COUNT_CASES],
)
def test_session_counts_match_the_case_table(
    label: str, exchange: str, start: date, end: date, expected: int
):
    assert market_clock.sessions_between(exchange, start, end) == expected


def test_counting_is_half_open_at_both_ends():
    """One day at a time across a known week, so the convention is pinned by
    arithmetic rather than by a single lucky range. Adding a day to `end` adds
    exactly the sessions that day contributes, and moving `start` forward removes
    the day it leaves behind."""
    monday, saturday = date(2026, 8, 17), date(2026, 8, 22)
    assert market_clock.sessions_between("XNYS", monday, monday) == 0
    running = 0
    for offset in range(5):
        day = monday + timedelta(days=offset)
        running += 1
        assert market_clock.sessions_between("XNYS", monday, day + timedelta(days=1)) == running
    assert market_clock.sessions_between("XNYS", monday, saturday) == 5
    assert market_clock.sessions_between("XNYS", monday + timedelta(days=1), saturday) == 4


def test_a_continuous_venue_counts_by_rule_and_not_by_a_row():
    """CRYPTO has no entry in the captured table at all, so the count has to come
    from the short circuit. Checked over a span that crosses a weekend and a US
    holiday, where any accidental read of an equity calendar would show."""
    assert market_clock.sessions_between("CRYPTO", date(2025, 12, 29), date(2026, 1, 5)) == 7
    assert market_clock.sessions_between("XNYS", date(2025, 12, 29), date(2026, 1, 5)) == 4


def test_an_inverted_range_is_a_caller_bug_and_says_so():
    with pytest.raises(ValueError, match="start <= end"):
        market_clock.sessions_between("XNYS", date(2026, 8, 20), date(2026, 8, 17))


def test_counting_refuses_where_the_capture_cannot_speak():
    """Both bounds, and each one separately -- a range half inside the capture is
    not a range we can count, and answering it with the covered half would be the
    silent partial the missing-is-not-zero rule exists to stop."""
    with pytest.raises(market_clock.CalendarUnavailable) as before:
        market_clock.sessions_between("XNYS", date(2019, 1, 2), date(2026, 8, 17))
    assert before.value.coverage == market_clock.BEFORE_VALID_FROM

    with pytest.raises(market_clock.CalendarUnavailable) as beyond:
        market_clock.sessions_between("XSHG", date(2026, 8, 17), date(2027, 3, 1))
    assert beyond.value.coverage == market_clock.BEYOND_VALID_THROUGH

    with pytest.raises(market_clock.CalendarUnavailable) as absent:
        market_clock.sessions_between("XSHE", date(2026, 8, 17), date(2026, 8, 22))
    assert absent.value.coverage == market_clock.NO_CALENDAR_FOR_EXCHANGE


def test_the_horizon_itself_is_countable():
    """`end` is exclusive, so a range ending the morning after the horizon holds
    no day past it. Refusing that would make the capture's own last day
    uncountable, which is not a claim the data supports.

    The exact count, not "no exception": a test whose only assertion is `>= 0`
    passes for a function that always answers zero, and would have passed with
    the coverage check deleted. XSHG's horizon is 2026-12-31, a Thursday the
    A-share calendar trades, so the answer is one."""
    horizon = market_clock.calendar_data.VALID_THROUGH["XSHG"]
    assert horizon == date(2026, 12, 31)
    assert market_clock.sessions_between("XSHG", horizon, horizon + timedelta(days=1)) == 1


# -- settlement --------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "exchange", "moment", "expected"),
    SETTLED_CASES,
    ids=[case[0] for case in SETTLED_CASES],
)
def test_settled_sessions_match_the_case_table(
    label: str, exchange: str, moment: str, expected: date
):
    assert market_clock.last_settled_session(exchange, datetime.fromisoformat(moment)) == expected


def test_settlement_never_runs_ahead_of_the_trading_day():
    """The binding relation between the two clock rules, walked hour by hour so a
    single lucky instant cannot carry it. A settled day that ran ahead of the
    trading day would mean a poller asking for a bar from a session still
    running -- a partial candle stored as a close."""
    differed = 0
    start = datetime(2026, 8, 17, tzinfo=UTC)
    for hour in range(24 * 7):
        moment = start + timedelta(hours=hour)
        settled = market_clock.last_settled_session("XNYS", moment)
        opened = market_clock.trading_day_of("XNYS", moment)
        assert settled <= opened, f"settlement ran ahead at {moment.isoformat()}"
        differed += settled != opened
    assert differed, "the two rules never disagreed, so the week proved nothing"


def test_the_two_rules_disagree_exactly_while_a_session_runs():
    """Named as its own case because it is the off-by-one a date-only rule would
    hide. 18:00Z is inside the US summer session; 21:00Z is after it."""
    mid = datetime(2026, 8, 19, 18, 0, tzinfo=UTC)
    after = datetime(2026, 8, 19, 21, 0, tzinfo=UTC)
    assert market_clock.trading_day_of("XNYS", mid) == date(2026, 8, 19)
    assert market_clock.last_settled_session("XNYS", mid) == date(2026, 8, 18)
    assert market_clock.trading_day_of("XNYS", after) == date(2026, 8, 19)
    assert market_clock.last_settled_session("XNYS", after) == date(2026, 8, 19)


def test_settlement_normalises_a_foreign_offset_before_reading_the_clock():
    """Same instant, two spellings. 16:00-04:00 is 20:00Z, which is the US summer
    close, so a rule that read the naive date would answer a day early."""
    aware = datetime(2026, 8, 19, 16, 0, tzinfo=timezone(-timedelta(hours=4)))
    assert market_clock.last_settled_session("XNYS", aware) == date(2026, 8, 19)


def test_settlement_refuses_a_naive_datetime():
    with pytest.raises(ValueError, match="aware"):
        market_clock.last_settled_session("XNYS", datetime(2026, 8, 19, 14, 0))
