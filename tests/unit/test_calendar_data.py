"""The captured calendar checks itself, because nothing else can.

Every other generated file in this repo has a drift gate that re-runs its
generator: `check_openapi_drift.py` and `check_api_types_drift.py` both exist
because a committed generated file can go stale and a stale one still parses.
`app/domain/calendar_data.py` cannot have that gate. Its generator needs
`exchange-calendars`, which is deliberately installed by neither CI nor the
image -- that is the whole point of capturing rather than depending.

So the substitute is this: structural invariants plus the known answers in
`tests/session_cases.py`, with no third-party import at all. It is what makes
an 86KB blob reviewable, and it is owed in the same commit as the blob.

The parsing here is deliberately a second implementation rather than an import
of `market_clock`. A test that read the data through the module it is checking
would pass on any pair of consistent mistakes.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.domain import calendar_data as cd
from tests.session_cases import CASES, COUNT_CASES

MINUTES_PER_DAY = 1440

# CRYPTO is answered by rule and is deliberately absent from the capture, so the
# raw table has nothing to compare for it. That absence is asserted below in its
# own right rather than skipped quietly.
TABLE_CASES = [case for case in CASES if case[1] != "CRYPTO"]
# Same exclusion, same reason: the continuous venue has no rows here to count.
TABLE_COUNT_CASES = [case for case in COUNT_CASES if case[1] != "CRYPTO"]


def _ranges(pattern: str) -> list[tuple[int, int]]:
    """'01:30-03:30,05:00-07:00' as minute pairs, parsed strictly."""
    out: list[tuple[int, int]] = []
    for chunk in pattern.split(","):
        start_text, _, end_text = chunk.partition("-")
        bounds = []
        for text in (start_text, end_text):
            hours, _, minutes = text.partition(":")
            bounds.append(int(hours) * 60 + int(minutes))
        out.append((bounds[0], bounds[1]))
    return out


def _minutes(text: str) -> int:
    """'14:30' as minutes from UTC midnight."""
    hours, _, minutes = text.partition(":")
    return int(hours) * 60 + int(minutes)


def _owner(exchange: str) -> str:
    return cd.ALIAS_OF.get(exchange, exchange)


def _pattern_on(exchange: str, day: date) -> str | None:
    owner = _owner(exchange)
    index = cd.SESSIONS[owner].get(day)
    return None if index is None else cd.PATTERNS[owner][index]


EXCHANGES = tuple(sorted(cd.VALID_FROM))


# -- structure ---------------------------------------------------------------


def test_every_exchange_has_a_horizon_and_a_source_of_sessions():
    """A name in one table and absent from another is the shape that reads as a
    trading calendar and answers nothing."""
    assert set(cd.VALID_FROM) == set(cd.VALID_THROUGH)
    for exchange in EXCHANGES:
        owner = _owner(exchange)
        assert owner in cd.SESSIONS, exchange
        assert owner in cd.PATTERNS, exchange


def test_an_alias_points_at_a_real_calendar_and_never_at_another_alias():
    """One hop, resolved by a dict lookup. A chain would need a loop to walk it,
    and a loop over data captured from a library is a loop that can not
    terminate."""
    for name, target in cd.ALIAS_OF.items():
        assert target in cd.SESSIONS, f"{name} aliases {target}, which owns no sessions"
        assert target not in cd.ALIAS_OF, f"{name} aliases {target}, which is itself an alias"
        assert name not in cd.SESSIONS, f"{name} is an alias and must carry no sessions"
        assert name not in cd.PATTERNS, f"{name} is an alias and must carry no patterns"


def test_every_session_date_lies_inside_its_own_horizon():
    """The horizon is what `market_clock` refuses past. A date outside it would be
    answerable and unreachable at the same time."""
    for exchange in EXCHANGES:
        owner = _owner(exchange)
        for day in cd.SESSIONS[owner]:
            assert cd.VALID_FROM[owner] <= day <= cd.VALID_THROUGH[owner], f"{owner} {day}"


def test_every_session_names_a_pattern_that_exists():
    for exchange, sessions in cd.SESSIONS.items():
        ceiling = len(cd.PATTERNS[exchange])
        for day, index in sessions.items():
            assert 0 <= index < ceiling, f"{exchange} {day} -> pattern {index}"


def test_no_pattern_is_unused():
    """A pattern nothing references is a capture that emitted a session and then
    filtered it out -- the id assignment and the horizon slice disagreeing."""
    for exchange, patterns in cd.PATTERNS.items():
        used = set(cd.SESSIONS[exchange].values())
        assert used == set(range(len(patterns))), exchange


@pytest.mark.parametrize("exchange", sorted(cd.PATTERNS))
def test_sessions_within_a_day_are_ordered_non_empty_and_do_not_overlap(exchange: str):
    for pattern in cd.PATTERNS[exchange]:
        ranges = _ranges(pattern)
        assert ranges, pattern
        for start, end in ranges:
            assert start < end, f"{exchange} {pattern}: empty or reversed"
        for earlier, later in zip(ranges, ranges[1:], strict=False):
            assert earlier[1] < later[0], f"{exchange} {pattern}: sessions touch or overlap"


@pytest.mark.parametrize("exchange", sorted(cd.PATTERNS))
def test_no_session_crosses_midnight_utc(exchange: str):
    """The invariant the whole encoding rests on.

    A session is minutes within one UTC day, so a venue whose session straddled
    midnight UTC would be silently truncated to the part that fits. Nothing
    captured here does; the capture script refuses by name if one ever would, and
    this is the assertion that the refusal was not skipped.
    """
    for pattern in cd.PATTERNS[exchange]:
        for start, end in _ranges(pattern):
            assert 0 <= start < end <= MINUTES_PER_DAY, f"{exchange} {pattern}"


def test_no_captured_calendar_has_a_gap_a_reader_could_not_walk():
    """`market_clock.trading_day_of` walks back day by day to the last session
    that opened, bounded by `valid_from` rather than by a maximum-closure
    constant. This is the measurement that made that choice: the longest real gap
    is **11 days** -- XSHG over Golden Week 2023 -- and the plausible guesses were
    all seven. Pinned so a re-capture that produced a year-long hole shows up here
    rather than as a slow walk somewhere else.
    """
    for exchange, sessions in cd.SESSIONS.items():
        days = sorted(sessions)
        gaps = [(later - earlier).days for earlier, later in zip(days, days[1:], strict=False)]
        assert max(gaps) <= 14, f"{exchange} has a {max(gaps)}-day gap"


def test_the_pseudo_exchange_and_the_missing_one_are_both_absent():
    """Two absences with different causes, and neither may be filled in.

    CRYPTO trades 24/7, which this encoding cannot express: its session ends at
    24:00, and that is the next date. `market_clock.is_continuous` answers for it
    ahead of any lookup here.

    XSHE is absent because `exchange_calendars` has no XSHE calendar --
    `get_calendar` raises. Shenzhen keys both `staleness` threshold tables, so it
    is the first real `no_calendar_for_exchange`, and aliasing it onto XSHG to
    close the hole would be an assumption wearing a measurement's clothes.
    """
    for table in (cd.VALID_FROM, cd.VALID_THROUGH, cd.SESSIONS, cd.PATTERNS, cd.ALIAS_OF):
        assert "CRYPTO" not in table
        assert "XSHE" not in table


def test_the_horizon_is_per_exchange_and_the_exchanges_really_disagree():
    """The reason `VALID_THROUGH` is read rather than chosen.

    US holidays are rule-derived and the library computes them years out; A-share
    holidays are announced yearly by the State Council with no derivable rule, so
    the library declines to claim them. Measured at capture, the gap is about a
    year and a half. A single chosen horizon would have invented the difference
    away and emitted confident A-share dates that nothing stands behind.
    """
    assert cd.VALID_THROUGH["XSHG"] < cd.VALID_THROUGH["XNYS"]


# -- known answers, from the shared table ------------------------------------


@pytest.mark.parametrize(
    ("label", "exchange", "day", "bounds"), TABLE_CASES, ids=[c[0] for c in TABLE_CASES]
)
def test_the_capture_holds_the_sessions_the_case_table_names(
    label: str, exchange: str, day: date, bounds: tuple[tuple[str, str], ...]
):
    """The same cases `test_market_clock.py` asserts, read straight off the data.

    This is the half that would notice a resolver quietly agreeing with itself:
    the module could alias, parse and offset consistently wrong and still match
    its own output. Here the table is compared against the literal rows the
    capture wrote.
    """
    pattern = _pattern_on(exchange, day)
    if not bounds:
        assert pattern is None, f"{exchange} {day} should be shut"
        return
    assert pattern is not None, f"{exchange} {day} should be a session"
    assert _ranges(pattern) == [(_minutes(a), _minutes(b)) for a, b in bounds]


@pytest.mark.parametrize(
    ("label", "exchange", "start", "end", "expected"),
    TABLE_COUNT_CASES,
    ids=[c[0] for c in TABLE_COUNT_CASES],
)
def test_the_capture_counts_the_same_sessions_market_clock_does(
    label: str, exchange: str, start: date, end: date, expected: int
):
    """The counting half of the two-readings arrangement.

    `market_clock.sessions_between` resolves aliases, short-circuits the
    continuous venue and checks coverage before it counts. This counts keys in
    the captured dict and does none of that, so the two agreeing means the
    resolver added no sessions of its own -- which is the only thing a single
    implementation checked against itself could not tell you.
    """
    table = cd.SESSIONS[cd.ALIAS_OF.get(exchange, exchange)]
    counted = sum(1 for day in table if start <= day < end)
    assert counted == expected
