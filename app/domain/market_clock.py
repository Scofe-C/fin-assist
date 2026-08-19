"""Trading days and sessions. Pure, zero I/O, multi-session aware.

The sole owner of "is this exchange open, and when" -- ARCHITECTURE.md section 5
-- and the module five stand-ins were written against while it did not exist.
Two questions, and Unit 26b added the second. **Where is this instant** --
`sessions`, `session_containing`, `trading_day_of` -- and **how many sessions
lie between two dates**: `sessions_between` and `last_settled_session`, which is
what the day-count stand-ins were written against.

`previous_trading_day` is still not here. It was named in the plan alongside the
other two and it acquired no caller, and a pure function with no caller is
exactly the shape Unit 6b already paid for. `sessions_between(x, d, d + 1) == 0`
answers the same question for anybody who needs it before then.

## Where the answers come from

`app/domain/calendar_data.py`, captured once from `exchange-calendars` by
`scripts/capture_exchange_calendar.py` and committed. The library is not a
runtime dependency and never becomes one: it drags in pandas and numpy for a
measured +198MB to answer a question whose answer is a few thousand dates.

Nothing here reads a file, so `domain/` keeps its zero-I/O property literally
rather than by argument. That matters more than it looks: the day-count half
will be read from `domain/staleness.py`, whose whole shape is "one age rule,
parameterised by the caller's own thresholds", and threading a loaded calendar
object through `staleness.freshness` and its callers in `services/market.py` and
the renderers would put I/O and a lifetime into the one module that has neither.

## Coverage is a token, and the answer is read before the data

Four states, and each one sends a reader somewhere different:

- `covered` -- ask away.
- `no_calendar_for_exchange` -- nobody captured this venue. XSHE is the live
  case: it keys both `staleness` threshold tables and `exchange_calendars` has
  no XSHE calendar at all, so no amount of re-capturing produces one.
- `before_valid_from` -- re-run the capture with a longer `--years-back`.
- `beyond_valid_through` -- re-run the capture; the horizon has been reached.

Three different fixes, so three different tokens. Collapsing any two of them is
the mistake `alert_engine.capability`'s closed set of four exists to correct,
made one layer down.

`covers()` returning a token while `sessions()` raises is two mechanisms for one
question, which is a deviation from this package's token-only precedent and is
deliberate. The token is what a caller *renders*; the exception is what catches
a caller who never asked. A `sessions()` that returned `()` for both a holiday
and an uncaptured exchange would make "we know it is shut" indistinguishable
from "we cannot say", which is the missing-is-not-zero rule at its plainest.

## A continuous venue is answered by rule, not by data

`CRYPTO` is not in the captured table and must not be. Its session ends at
24:00, which is the next date, so it cannot be stored as minutes inside one UTC
day -- and enumerating 1,825 identical rows to say "always open" would be noise
that a reviewer has to read past. `is_continuous` short-circuits ahead of every
lookup, and it is also what `services/alerts.CONTINUOUS_EXCHANGES` used to be.

## Sessions are half-open

`[start, end)`, matching the minute-bar range predicate. A trade stamped exactly
at the close belongs to the next interval, not this one, and picking the other
convention would put one instant in two sessions on a venue with a lunch break.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from app.domain import calendar_data

COVERED = "covered"
NO_CALENDAR_FOR_EXCHANGE = "no_calendar_for_exchange"
BEFORE_VALID_FROM = "before_valid_from"
BEYOND_VALID_THROUGH = "beyond_valid_through"

CALENDAR_COVERAGE = (
    COVERED,
    NO_CALENDAR_FOR_EXCHANGE,
    BEFORE_VALID_FROM,
    BEYOND_VALID_THROUGH,
)

# Venues that trade continuously, so every UTC day is one session and there is
# no calendar to capture or to go stale. A rule rather than a row; see the
# module docstring.
CONTINUOUS_EXCHANGES = frozenset({"CRYPTO"})

MINUTES_PER_DAY = 1440


class CalendarUnavailable(Exception):
    """This capture cannot speak for that exchange on that day.

    Carries the coverage token rather than only a sentence, so a caller that
    catches it can still render the right refusal instead of re-deriving it from
    the message.
    """

    def __init__(self, exchange: str, day: date, coverage: str) -> None:
        self.exchange = exchange
        self.day = day
        self.coverage = coverage
        super().__init__(f"no calendar answer for {exchange} on {day.isoformat()}: {coverage}")


@dataclass(frozen=True, slots=True)
class Session:
    """One continuous stretch of trading, half-open, both ends aware UTC."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        for label, moment in (("start", self.start), ("end", self.end)):
            if moment.tzinfo is None:
                raise ValueError(f"Session.{label} must be timezone-aware")
        if self.start >= self.end:
            raise ValueError("Session.start must be strictly before Session.end")

    def contains(self, moment: datetime) -> bool:
        """Half-open: the close instant belongs to whatever comes next."""
        return self.start <= moment < self.end


def _parse_pattern(pattern: str) -> tuple[tuple[int, int], ...]:
    """'01:30-03:30,05:00-07:00' as minute offsets from UTC midnight."""
    ranges: list[tuple[int, int]] = []
    for chunk in pattern.split(","):
        start_text, _, end_text = chunk.partition("-")
        bounds: list[int] = []
        for text in (start_text, end_text):
            hours, _, minutes = text.partition(":")
            bounds.append(int(hours) * 60 + int(minutes))
        ranges.append((bounds[0], bounds[1]))
    return tuple(ranges)


# Parsed once at import. Seven patterns across three calendars, so this is not
# an optimisation -- it is one place for the string format to be understood,
# rather than a parse in the middle of every lookup.
_PARSED: dict[str, tuple[tuple[tuple[int, int], ...], ...]] = {
    exchange: tuple(_parse_pattern(p) for p in patterns)
    for exchange, patterns in calendar_data.PATTERNS.items()
}


def _owner(exchange: str) -> str:
    """The calendar an exchange actually reads from.

    The capture aliases exchanges whose calendars it found byte-identical --
    XNAS and XNYS onto ARCX today -- so the lookup is one hop. Deliberately not
    a loop: a chain would need one, and a loop over captured data is a loop that
    can fail to terminate.
    """
    return calendar_data.ALIAS_OF.get(exchange, exchange)


def is_continuous(exchange: str) -> bool:
    """Whether this venue trades without sessions, so a UTC day is one stretch.

    The replacement for `services/alerts.CONTINUOUS_EXCHANGES`, which was the
    smallest piece of this module a caller had needed while it did not exist.
    """
    return exchange in CONTINUOUS_EXCHANGES


def covers(exchange: str, day: date) -> str:
    """Whether this capture can answer for that exchange on that day.

    One of `CALENDAR_COVERAGE`. Asked before any session question, so a refusal
    that no data can fix is never reported as a data problem -- the same
    ordering `alert_engine.capability` follows and that `docs/LESSONS.md`
    records this codebase getting wrong once already.
    """
    if is_continuous(exchange):
        return COVERED
    owner = _owner(exchange)
    if owner not in calendar_data.SESSIONS:
        return NO_CALENDAR_FOR_EXCHANGE
    if day < calendar_data.VALID_FROM[owner]:
        return BEFORE_VALID_FROM
    if day > calendar_data.VALID_THROUGH[owner]:
        return BEYOND_VALID_THROUGH
    return COVERED


def sessions(exchange: str, day: date) -> tuple[Session, ...]:
    """Every session on that UTC day, in order. Empty means the venue was shut.

    Raises `CalendarUnavailable` where `covers()` does not say `COVERED`, so an
    unanswerable day can never be mistaken for a holiday.
    """
    coverage = covers(exchange, day)
    if coverage != COVERED:
        raise CalendarUnavailable(exchange, day, coverage)

    midnight = datetime.combine(day, time.min, tzinfo=UTC)
    if is_continuous(exchange):
        return (Session(midnight, midnight + timedelta(days=1)),)

    owner = _owner(exchange)
    index = calendar_data.SESSIONS[owner].get(day)
    if index is None:
        return ()
    return tuple(
        Session(midnight + timedelta(minutes=start), midnight + timedelta(minutes=end))
        for start, end in _PARSED[owner][index]
    )


def trading_day_of(exchange: str, moment: datetime) -> date:
    """The trading day this instant belongs to: the last one whose first session
    has opened.

    ## Why it needs a definition at all

    The obvious reading -- the exchange-local date -- is right, and this cannot
    compute it. `calendar_data` stores each session already resolved to UTC and
    carries no timezone per venue, which is what makes daylight saving and
    half-days data rather than logic. So the rule is session-anchored instead,
    and it agrees with the exchange-local date exactly where the design document
    cares: `docs/blocks/02-database.md` says a US job enqueued at 21:00 ET
    "still belongs to that session's day", and 21:00 ET is 01:00Z the next
    morning, after that session opened and before the next one does.

    Where it differs from a local date is the small hours before an open, and
    there the session answer is the more useful one: nothing has happened on the
    new trading day yet.

    ## The property everything downstream depends on

    **Monotonic non-decreasing in `moment`.** `alert_engine` rolls the day over
    on `reading.trading_day != status.trading_day`, zeroing `fire_count_today`,
    so a definition that ever went backwards would reset the daily mail cap
    twice in one day. Walking back to the last *opened* session gives that for
    free; anchoring on the closing bell or on the containing session would not,
    because both leave the hours between sessions to fall backwards into.

    ## The walk terminates on the capture, not on a guess

    Bounded by `valid_from` rather than by a maximum-closure constant, so there
    is no number here to get wrong. There nearly was: the longest gap in the
    captured data is **11 days** -- XSHG over Golden Week 2023 -- and any
    plausible guess at "the longest a market can be shut" would have been seven.
    Running off the start of the capture raises `before_valid_from` through
    `sessions()`, which is the honest answer: we walked back as far as we can
    see and found no session.
    """
    if moment.tzinfo is None:
        raise ValueError("market_clock needs an aware datetime")
    utc = moment.astimezone(UTC)
    day = utc.date()
    while True:
        found = sessions(exchange, day)
        if found and found[0].start <= utc:
            return day
        day -= timedelta(days=1)


def sessions_between(exchange: str, start: date, end: date) -> int:
    """How many trading days lie in `[start, end)`. Half-open, like everything here.

    The unit the day-count stand-ins should always have used. "Fourteen calendar
    days" was never the question anybody meant; it was the crude substitute for
    "has this market traded since", chosen because nothing could answer that. The
    difference is not small on the venues it was sized against -- Shanghai over
    Spring Festival week is five weekdays and **zero** sessions, so a
    calendar-day count spends its whole tolerance on a closure and has nothing
    left for the failure it exists to catch.

    Half-open matches `Session.contains` and the minute-bar range predicate, and
    gives `sessions_between(x, d, d) == 0` for free.

    ## Which days must be covered

    The days actually counted, so `end` is checked one day back. A range that
    ends the morning after the capture's horizon is answerable, because no day
    past the horizon is inside it -- and refusing it would make the last day of
    the capture uncountable, which is not a claim the data supports.

    A continuous venue is answered by rule: every day is a session, so the count
    is the plain difference. That is asserted rather than assumed, because it is
    the one exchange with no row to read.
    """
    if end < start:
        raise ValueError(f"sessions_between needs start <= end, got {start} and {end}")
    last_counted = end - timedelta(days=1) if end > start else start
    for bound in (start, last_counted):
        coverage = covers(exchange, bound)
        if coverage != COVERED:
            raise CalendarUnavailable(exchange, bound, coverage)

    if is_continuous(exchange):
        return (end - start).days

    table = calendar_data.SESSIONS[_owner(exchange)]
    count = 0
    day = start
    while day < end:
        if day in table:
            count += 1
        day += timedelta(days=1)
    return count


def last_settled_session(exchange: str, moment: datetime) -> date:
    """The last trading day whose **final** session has closed at or before `moment`.

    The other half of `trading_day_of`, and the two are deliberately different
    rules rather than one with a flag. `trading_day_of` anchors on the last
    session to have *opened*, because that is which day an event belongs to;
    this anchors on the last one to have *closed*, because that is which day has
    a bar. Mid-session they disagree by exactly one day, and that disagreement is
    the whole reason a poller must never ask for today: a running session has no
    settled close, only a partial candle.

    So `last_settled_session <= trading_day_of` always, and a caller that reaches
    for the wrong one gets an off-by-one that only appears while a market is
    open -- which is to say, never in a test that pins its clock to midnight.

    The **final** session, not any closed session: Hong Kong's lunch break ends a
    session at 04:00Z and settles nothing. Reading `sessions()[-1]` rather than
    "a session has ended" is what keeps a two-session venue from settling twice.

    Bounded by `valid_from` like `trading_day_of`, and for the same measured
    reason -- see its docstring for the eleven-day gap that removed the constant
    this walk would otherwise have needed.
    """
    if moment.tzinfo is None:
        raise ValueError("market_clock needs an aware datetime")
    utc = moment.astimezone(UTC)
    day = utc.date()
    while True:
        found = sessions(exchange, day)
        if found and found[-1].end <= utc:
            return day
        day -= timedelta(days=1)


def session_containing(exchange: str, moment: datetime) -> Session | None:
    """The session this instant falls inside, or None if the venue is shut then.

    `None` covers the lunch break as well as the closed day, which is the point:
    a caller asking "is this venue trading right now" gets one answer, and a
    caller that needs to know which of the two it was asks `sessions()`.
    """
    if moment.tzinfo is None:
        raise ValueError("market_clock needs an aware datetime")
    utc = moment.astimezone(UTC)
    for session in sessions(exchange, utc.date()):
        if session.contains(utc):
            return session
    return None
