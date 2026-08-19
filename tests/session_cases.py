"""Trading sessions, as data.

This table is the specification. It is imported by the test that reads
`app/domain/calendar_data.py` directly and by the test that drives
`app/domain/market_clock.py`, and both assert the same expectations -- the same
arrangement `tests/ordering_cases.py` uses, and for the same reason: the raw
capture and the module that resolves it are two implementations of one answer,
and a case added here is enforced on both.

It carries the whole multi-session requirement on its own. ARCHITECTURE.md
section 5 asks `market_clock` to support several sessions per day for the
A-share and Hong Kong lunch breaks, and no seeded instrument uses XSHG, XSHE or
XHKG -- so no fixture, no page and no live path exercises a two-session day.
This table is the only thing that does, which is why the lunch-break cases carry
their exact minutes rather than a "has a break" flag.

Times are UTC. `24:00` appears once, for the continuous venue, and means the
midnight that ends the day rather than the one that starts it.

Unit 26b added the two counting tables. They are here rather than in the test
module for the same reason as the rest: `COUNT_CASES` is what "fourteen calendar
days was the wrong unit" means concretely, and a claim that big belongs where it
can be read without the code beside it.
"""

from __future__ import annotations

from datetime import date

# (label, exchange, day, expected sessions as UTC "HH:MM" pairs)
# An empty tuple means the exchange was covered and shut -- a holiday or a
# weekend -- which is a different answer from a date the capture cannot speak
# for at all. Those live in COVERAGE_CASES below.
CASES: tuple[tuple[str, str, date, tuple[tuple[str, str], ...]], ...] = (
    # -- one session a day ---------------------------------------------------
    ("an ordinary US winter session", "XNYS", date(2026, 1, 5), (("14:30", "21:00"),)),
    ("an ordinary US summer session", "XNYS", date(2026, 7, 6), (("13:30", "20:00"),)),
    # The alias has to resolve, and only a case can prove it: XNAS and XNYS
    # carry no sessions of their own -- the capture found them byte-identical to
    # ARCX and aliased them, so a broken lookup would report a US equity as
    # having no calendar rather than as having the wrong one.
    ("an aliased exchange resolves to its owner", "XNAS", date(2026, 1, 5), (("14:30", "21:00"),)),
    ("the alias owner answers for itself too", "ARCX", date(2026, 1, 5), (("14:30", "21:00"),)),
    # -- the DST pair --------------------------------------------------------
    # Both Mondays, either side of the 2026 transition. The claim the encoding
    # makes is that daylight saving is data and not logic; these two dates are
    # the only thing that proves the capture really resolved it.
    ("the Monday before the US DST change", "XNYS", date(2026, 3, 2), (("14:30", "21:00"),)),
    ("the Monday after the US DST change", "XNYS", date(2026, 3, 9), (("13:30", "20:00"),)),
    # -- half-days, which the design documents never mention -----------------
    (
        "the US day after Thanksgiving closes early",
        "XNYS",
        date(2026, 11, 27),
        (("14:30", "18:00"),),
    ),
    # A different shape of half-day, and the reason the two are not one case: a
    # US half-day shortens its single session, while Hong Kong finishes the
    # morning and never reopens. A renderer that assumed "half-day means one
    # short range" would be right about one of them.
    ("a Hong Kong half-day drops the afternoon", "XHKG", date(2026, 12, 24), (("01:30", "04:00"),)),
    # -- two sessions a day --------------------------------------------------
    (
        "Shanghai has a lunch break",
        "XSHG",
        date(2026, 8, 18),
        (("01:30", "03:30"), ("05:00", "07:00")),
    ),
    (
        "Hong Kong has a lunch break, and not the same one",
        "XHKG",
        date(2026, 8, 18),
        (("01:30", "04:00"), ("05:00", "08:00")),
    ),
    # -- covered and shut ----------------------------------------------------
    ("New Year is not a US session", "XNYS", date(2026, 1, 1), ()),
    ("a Saturday is not a US session", "XNYS", date(2026, 8, 15), ()),
    # The closure the fourteen-calendar-day stand-ins were sized against,
    # stated as a fact rather than carried in a comment. All five are weekdays --
    # and `COUNT_CASES` below turns that into the number that retired one of
    # them: five weekdays, zero sessions.
    ("Shanghai is shut all Spring Festival week", "XSHG", date(2026, 2, 18), ()),
    # The same date, two venues, two answers -- Hong Kong trades a half-day on
    # Lunar New Year's Eve while Shanghai is already shut. Nothing else in this
    # repo would notice if one calendar quietly answered for the other.
    (
        "Hong Kong trades the morning of Lunar New Year's Eve",
        "XHKG",
        date(2026, 2, 16),
        (("01:30", "04:00"),),
    ),
    ("Shanghai is shut on the same day", "XSHG", date(2026, 2, 16), ()),
    # -- the continuous venue ------------------------------------------------
    # Not in the captured table at all, and it must not be: its session ends at
    # 24:00, which is the next date, so it cannot be stored as minutes inside
    # one UTC day. market_clock answers it by rule.
    ("crypto trades the whole UTC day", "CRYPTO", date(2026, 8, 18), (("00:00", "24:00"),)),
    ("crypto trades on a US holiday too", "CRYPTO", date(2026, 1, 1), (("00:00", "24:00"),)),
    ("crypto trades on a Saturday too", "CRYPTO", date(2026, 8, 15), (("00:00", "24:00"),)),
)

# (label, exchange, day, expected coverage token)
#
# The tokens are literal strings rather than imports from `market_clock`, so
# this module stays readable by a test that must not see the module it
# specifies. `tests/unit/test_market_clock.py` asserts the constants match.
COVERAGE_CASES: tuple[tuple[str, str, date, str], ...] = (
    ("an ordinary covered date", "XNYS", date(2026, 1, 5), "covered"),
    # Shenzhen keys both `staleness` threshold tables and `exchange_calendars`
    # has no such calendar, so this is the first refusal that no amount of
    # re-capturing fixes.
    ("an exchange with no calendar at all", "XSHE", date(2026, 1, 5), "no_calendar_for_exchange"),
    ("an exchange nobody has heard of", "XNOPE", date(2026, 1, 5), "no_calendar_for_exchange"),
    # The horizon is per exchange and these two cases are why. Same date, and
    # the A-share capture stops at 2026-12-31 while the US one runs to
    # 2027-08-19: the library declines to claim State Council holidays it has no
    # announcement for, and a single chosen horizon would have invented them.
    ("past the A-share horizon", "XSHG", date(2027, 3, 1), "beyond_valid_through"),
    ("the same date is still covered in New York", "XNYS", date(2027, 3, 1), "covered"),
    ("before the capture window starts", "XNYS", date(2019, 1, 2), "before_valid_from"),
    # A continuous venue has no horizon to be past. It is answered by rule, so
    # there is no capture to go stale.
    ("crypto is covered far past every horizon", "CRYPTO", date(2099, 1, 1), "covered"),
)


# (label, exchange, start, end, expected count) -- half-open [start, end).
#
# Every expected value here is one a reader can check against a wall calendar
# without opening `calendar_data.py`. That is the point of the table: it is the
# specification, so a case whose answer can only be got by running the code
# would be pinning the implementation to itself.
COUNT_CASES: tuple[tuple[str, str, date, date, int], ...] = (
    ("an empty range", "XNYS", date(2026, 8, 17), date(2026, 8, 17), 0),
    ("one plain US week", "XNYS", date(2026, 8, 17), date(2026, 8, 22), 5),
    ("a weekend on its own", "XNYS", date(2026, 8, 15), date(2026, 8, 17), 0),
    # A holiday inside the week takes one off. New Year's Day 2026 is a
    # Thursday, so the week runs Mon-Wed plus Friday.
    ("the week New Year falls in", "XNYS", date(2025, 12, 29), date(2026, 1, 5), 4),
    # Thanksgiving week has both shapes in it: Thursday is shut and Friday is a
    # half-day. A shortened session is still one session, and this is the case
    # that says so -- `tests/session_cases.CASES` already pins 2026-11-27 as a
    # 14:30-18:00 day.
    ("Thanksgiving week, half-day and all", "XNYS", date(2026, 11, 23), date(2026, 11, 30), 4),
    # The case the whole unit is about. Five weekdays, zero sessions -- so a
    # tolerance expressed in calendar days spends all of it on a closure and has
    # none left for the failure it was written to catch.
    (
        "Shanghai trades on no day of Spring Festival week",
        "XSHG",
        date(2026, 2, 16),
        date(2026, 2, 21),
        0,
    ),
    # Answered by rule rather than by a row, so it is the one count that would
    # silently become zero if the continuous branch were dropped.
    ("crypto counts every calendar day", "CRYPTO", date(2026, 8, 15), date(2026, 8, 22), 7),
)

# (label, exchange, moment as an ISO UTC string, expected trading day)
#
# `last_settled_session` is the half of the clock a poller reads, and every case
# below is about the same distinction: a session that has *opened* is not a
# session that has *closed*. The pairs either side of a close instant are the
# ones that would pass under a date-only rule and are the reason there is one.
SETTLED_CASES: tuple[tuple[str, str, str, date], ...] = (
    # US summer time: the session runs 13:30-20:00Z.
    ("mid-session, today has not settled", "XNYS", "2026-08-19T18:00:00Z", date(2026, 8, 18)),
    ("one minute before the close, still not", "XNYS", "2026-08-19T19:59:00Z", date(2026, 8, 18)),
    # Half-open again: the close instant belongs to what comes after, so the
    # session is over at exactly 20:00.
    ("at the close instant, it has", "XNYS", "2026-08-19T20:00:00Z", date(2026, 8, 19)),
    ("after the close, it has", "XNYS", "2026-08-19T21:00:00Z", date(2026, 8, 19)),
    # The hour `daily_bucket` actually fires at, so this is the value the bar
    # poller sees in production rather than a value chosen for the test.
    ("the scheduler's own midnight", "XNYS", "2026-08-19T00:00:00Z", date(2026, 8, 18)),
    # Monday 00:00Z has to reach past two shut days. A UTC "yesterday" answers
    # Sunday here, which is not a trading day at all.
    ("Monday morning reaches back to Friday", "XNYS", "2026-08-17T00:00:00Z", date(2026, 8, 14)),
    # Hong Kong trades 01:30-04:00 and 05:00-08:00. The lunch break ends a
    # session and settles nothing, which is why the rule reads the *last* one.
    ("the lunch break settles nothing", "XHKG", "2026-08-18T04:30:00Z", date(2026, 8, 17)),
    ("the afternoon close settles the day", "XHKG", "2026-08-18T08:00:00Z", date(2026, 8, 18)),
    # A continuous venue settles the previous day at every instant, including
    # midnight -- its session ends at the midnight that starts the next date.
    ("crypto settles yesterday at midnight", "CRYPTO", "2026-08-19T00:00:00Z", date(2026, 8, 18)),
    (
        "crypto still settles yesterday at 23:59",
        "CRYPTO",
        "2026-08-19T23:59:00Z",
        date(2026, 8, 18),
    ),
)
