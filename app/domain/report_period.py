"""Which week or month a report is about, and when one has closed.

Pure, zero I/O. Block 07 section 2.3 fixes a report's period against the primary
market of the user's base currency -- USD to XNYS -- and this module is that rule.

## The bounds are Gregorian, and the reason is a unique key

The tempting definition of a weekly period is "the first session to the last
session of the trading week", which reads better and is what section 2.3's phrase
suggests. It is the wrong choice here, and the argument is not aesthetic.

`report` carries `UNIQUE (user_id, period_kind, period_start)`. A session-derived
`period_start` is a fact about `calendar_data.py`, and that file is a **capture**:
re-run `scripts/capture_exchange_calendar.py` with a corrected holiday and the
first session of some week moves by a day. The unique key would then cheerfully
admit a *second* row for the same week, and the archive would hold two documents
claiming to be the same period with no way to tell which one a reader was sent.

A Gregorian bound cannot move. Monday to Sunday is a property of the calendar
everyone shares, the first to the last of a month likewise, and neither depends on
an artefact this repository can regenerate.

Nothing is lost by it, because the session information a reader actually wants is
`sessions_count`, which is written into `facts` precisely so the boundary is
auditable after the fact. A period says which days it spans *and* how many of them
the market was open.

## And that decides the trigger too

Because the bounds are arithmetic, "has this period closed" is one comparison --
`period.end <= trading_day` -- rather than a calendar lookup. Three things follow,
and the third is why it matters:

- it cannot raise `CalendarUnavailable` in the middle of deciding whether to do
  any work at all, which a session lookup can and does past the capture horizon;
- a month-end that is also a Friday closes two periods, and that falls out of the
  comparison rather than needing a branch;
- a period the scheduler slept through stays closed. `periods_closed_on` looks
  back a bounded number of periods, so a week lost to a queue outage is produced
  the moment the chain recovers, instead of being lost for seven days.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.domain import market_clock

# The two `report.period_kind` accepts (migration 008's CHECK). Restated rather
# than imported because migrations are not importable, and a test asserts the two
# agree -- which is the same arrangement `domain/types.TXN_KINDS` has with the
# `txn` CHECK, for the same reason.
PERIOD_KINDS: tuple[str, ...] = ("weekly", "monthly")

# Which market's calendar a base currency reports against. A closed map with no
# default: a currency nobody has decided a calendar for has no auditable period
# boundary, and picking one silently would put an unstated assumption underneath
# every figure in the document.
PERIOD_CALENDAR: dict[str, str] = {"USD": "XNYS"}

# How far back a single run will look for periods that closed and produced nothing.
# Four is a month of weeks: long enough that an outage of a few days is repaired
# without anyone noticing, short enough that a long silence is a human's problem
# rather than a queue that quietly regenerates a quarter. Deeper history is what
# `backfill_reports` is for, and it is manual because it costs money.
MAX_CATCHUP_PERIODS = 4


class UnknownReportingCalendar(Exception):
    """No calendar has been decided for this base currency, so no period exists.

    Raised rather than defaulting to XNYS. A report whose period boundary came from
    a guess would carry `period.calendar` as a claim nobody made, and every figure
    inside it inherits that frame.
    """

    def __init__(self, base_currency: str) -> None:
        self.base_currency = base_currency
        super().__init__(
            f"no reporting calendar for base currency {base_currency!r}; "
            f"known: {sorted(PERIOD_CALENDAR)}"
        )


@dataclass(frozen=True, slots=True)
class Period:
    """One reporting period. Both bounds inclusive, both Gregorian.

    `calendar` travels with the period rather than being looked up again at each
    use, because it is part of what the period *is* -- two users on different base
    currencies have different Julys, and a figure that forgot which one it came
    from cannot be compared with anything.
    """

    kind: str
    start: date
    end: date
    calendar: str

    def __post_init__(self) -> None:
        if self.kind not in PERIOD_KINDS:
            raise ValueError(f"unknown period kind {self.kind!r}; expected one of {PERIOD_KINDS}")
        if self.end < self.start:
            raise ValueError(f"a period ends after it starts: {self.start} .. {self.end}")

    def closed_by(self, day: date) -> bool:
        """Whether this period had ended by the close of `day`."""
        return self.end <= day

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def calendar_for(base_currency: str) -> str:
    """The reporting calendar for a base currency, or a refusal naming it."""
    try:
        return PERIOD_CALENDAR[base_currency]
    except KeyError as exc:
        raise UnknownReportingCalendar(base_currency) from exc


def _last_day_of_month(day: date) -> date:
    first_of_next = (
        date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)
    )
    return first_of_next - timedelta(days=1)


def period_containing(kind: str, day: date, calendar: str) -> Period:
    """The period of that kind which `day` falls inside.

    ISO weeks, so a week runs Monday to Sunday. That is the boundary the rest of
    the world writes dates against, and picking the trading week instead would make
    `period_start` depend on a captured artefact -- see the module docstring.
    """
    if kind == "weekly":
        start = day - timedelta(days=day.isoweekday() - 1)
        return Period(kind, start, start + timedelta(days=6), calendar)
    if kind == "monthly":
        return Period(kind, day.replace(day=1), _last_day_of_month(day), calendar)
    raise ValueError(f"unknown period kind {kind!r}; expected one of {PERIOD_KINDS}")


def previous_period(period: Period) -> Period:
    """The period of the same kind immediately before this one.

    Reached by stepping one day back from `start` and asking what contains it,
    rather than by subtracting seven days or a month. Month lengths differ and
    subtracting a month is not an operation dates have; the day before the first is
    unambiguous in every calendar.
    """
    return period_containing(period.kind, period.start - timedelta(days=1), period.calendar)


def periods_closed_on(
    trading_day: date, calendar: str, *, limit: int = MAX_CATCHUP_PERIODS
) -> tuple[Period, ...]:
    """Every period, of every kind, that had closed by `trading_day`. Oldest first.

    `limit` is per kind, so the result holds at most `limit * len(PERIOD_KINDS)`
    entries. Oldest first because `prev_period` reads the preceding period's stored
    facts: producing a catch-up run newest-first would leave each report unable to
    see the one it should compare against, and the whole run would report
    `no_prior_period`.

    A day that closes both a month and a week yields both, which is the ordinary
    case for the last Friday of a month and needs no special handling at all.
    """
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit}")

    found: list[Period] = []
    for kind in PERIOD_KINDS:
        period = period_containing(kind, trading_day, calendar)
        while not period.closed_by(trading_day):
            period = previous_period(period)
        for _ in range(limit):
            found.append(period)
            period = previous_period(period)
    return tuple(sorted(found, key=lambda item: (item.start, item.kind)))


def sessions_in(period: Period) -> tuple[date, ...]:
    """Every day inside the period on which the market opened, in order.

    The days and not only their count, because a report has two questions to ask
    of them. `facts.period.sessions_count` wants the number -- the auditable frame
    section 2.3 asks for. `facts.data_quality.coverage` wants to know **which** of
    them could be valued, and a count cannot answer that.

    The one place this module touches the captured calendar at all; everything
    about a period's bounds is Gregorian, for the reason in the module docstring.

    Propagates `market_clock.CalendarUnavailable` rather than answering. A period
    whose sessions cannot be established has an unauditable frame, and the frame is
    what every other number in the document hangs off -- so the caller writes no
    report rather than one that fails its own audit requirement.
    """
    days: list[date] = []
    day = period.start
    while day <= period.end:
        if market_clock.sessions(period.calendar, day):
            days.append(day)
        day += timedelta(days=1)
    return tuple(days)


def sessions_count(period: Period) -> int:
    """How many sessions the market held inside the period.

    Defined as the length of `sessions_in` rather than as its own call to
    `sessions_between`, so there is one implementation and not two that could
    disagree. A test asserts the two agree anyway, which is the point of having
    `sessions_between` remain an independent counter.
    """
    return len(sessions_in(period))
