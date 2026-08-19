"""How old a quote may be before the alert side refuses it, or the display side hides it.

Block 03 gives two threshold tables, alert-side and display-side, and is
explicit that they must not be mixed. Both are here now. The alert table is
what the last-price TTL is derived from in Unit 3 and what the evaluator reads
in Unit 5; the display table arrived with valuation, which is the first thing
that had to decide whether to *show* an old price rather than whether to alert
on one.

Why the two differ at all: a quote 5 minutes old is fine to *show* (greyed
out, labelled) and unacceptable to *alert* on. Showing a stale number to a
human who can see the label costs nothing; firing an email off one is a false
alarm. Same data, opposite tolerance.

They are two dicts and not one parameterised table on purpose. A single table
with a multiplier would tie the two tolerances together, and the next time one
of them needs to move the other would move with it silently -- which is the
mixing the design forbids, arrived at by refactoring rather than by decision.
"""

from __future__ import annotations

from datetime import datetime

from app.domain.types import DAILY_CLOSE, LIVE

# Seconds. Beyond this the alert side treats the quote as absent -- meaning
# INSUFFICIENT_DATA, never a fallback value.
ALERT_MAX_AGE_SECONDS: dict[str, int] = {
    "XNYS": 60,
    "XNAS": 60,
    "ARCX": 60,
    "CRYPTO": 30,
    "XSHG": 180,
    "XSHE": 180,
    "XHKG": 180,
}

# An exchange we have no entry for gets the *strictest* threshold, not the
# most lenient. An unknown exchange is a gap in our own configuration, and the
# safe direction to fail is towards INSUFFICIENT_DATA -- a missed alert is a
# smaller failure than one fired off a price nobody can vouch for.
DEFAULT_ALERT_MAX_AGE_SECONDS = min(ALERT_MAX_AGE_SECONDS.values())


def alert_max_age_seconds(exchange: str) -> int:
    return ALERT_MAX_AGE_SECONDS.get(exchange, DEFAULT_ALERT_MAX_AGE_SECONDS)


# Seconds. Up to this age a price renders as current; past it, it renders greyed
# and labelled with its age -- still shown, because a reader who can see the
# label loses nothing and gains the number.
DISPLAY_MAX_AGE_SECONDS: dict[str, int] = {
    "XNYS": 600,
    "XNAS": 600,
    "ARCX": 600,
    "CRYPTO": 300,
    "XSHG": 1800,
    "XSHE": 1800,
    "XHKG": 1800,
}

# Unlike the alert default, an unknown exchange gets the most *lenient* display
# threshold, and the asymmetry is the point. Failing strict on the alert side
# means a missed email; failing strict here means hiding a number we have from a
# person who asked for it, over an exchange code missing from our own config.
DEFAULT_DISPLAY_MAX_AGE_SECONDS = max(DISPLAY_MAX_AGE_SECONDS.values())

# Past this, no number is presented as current at all -- the row says "last known
# 61,251 at 14:52" instead. One hour for every exchange, deliberately flat: the
# question it answers is not "is this exchange slow" but "would a reader mistake
# this for a live price", and an hour is past mistaking for every market.
#
# This is the tier that cannot exist without a durable price source. The Redis
# TTL is `alert_max_age_seconds * 3` -- ninety seconds for CRYPTO -- so by the
# time a quote reaches this age the key is long gone, and there would be nothing
# to print. `services/market.get_quotes` degrading to the last `minute_bar` close
# is what makes this line reachable rather than theoretical.
DISPLAY_UNAVAILABLE_AFTER_SECONDS = 3600

# What a renderer or a tool result is allowed to say about a price's age.
#
# Four states, not the design's three, and the fourth is the important one:
# `unavailable` means we had a price and it is too old to show as current, while
# `missing` means we never had one. They lead to different sentences -- "last
# known 61,251 at 14:52" against "no price for this instrument" -- and collapsing
# them would make a dead feed indistinguishable from an instrument nobody streams.
FRESH = "fresh"
STALE = "stale"
UNAVAILABLE = "unavailable"
MISSING = "missing"

DISPLAY_FRESHNESS = (FRESH, STALE, UNAVAILABLE, MISSING)


def display_max_age_seconds(exchange: str) -> int:
    return DISPLAY_MAX_AGE_SECONDS.get(exchange, DEFAULT_DISPLAY_MAX_AGE_SECONDS)


# Calendar days a settled daily close stays usable as a mark.
#
# **Age in seconds is the wrong axis for a close.** The seconds tables exist so a
# stale *tick* is never presented as current; a session close is not a stale tick,
# it is the last settled price, and marking a position to the last close is what
# every broker statement does. Judged in seconds, yesterday's close is 24 hours
# old and would be refused outright -- so a portfolio of instruments with no live
# feed would have no total, no weights and nothing to draw.
#
# A close within this window reads STALE, never FRESH: it is shown, greyed,
# labelled with its date, and -- under StalePolicy.for_display, whose `on_stale`
# is 'flag' -- it is *valued*. Past the window it is UNAVAILABLE, so the row shows
# "last known X at T" and the total is withheld.
#
# **The last stand-in on this path, and Unit 26b left it deliberately.** Its
# sibling below now counts sessions; this one still counts calendar days, and
# they are no longer even the same unit -- which is the one good thing about the
# gap, since two counts in two units cannot be quietly aliased.
#
# What blocks it is not the calendar. It is that `close_within_window` takes an
# **age in seconds**, and no number of seconds can be turned into a session
# count: that needs the bar's own date and a `now`. Changing the signature
# reaches `freshness`, `StalePolicy.judge` in `domain/valuation.py`, both
# `display_freshness` callers and `services/market.price_points` -- and past that,
# XSHE keys both threshold tables and has no captured calendar at all, so the
# calendar-day rule survives underneath as the uncovered-venue fallback whatever
# else happens. The change adds a path beside this constant rather than removing
# it, which is why it is a named gap and not an oversight.
#
# The number itself: the real question is "has there been a trading session
# since", and the crude substitute is "how long can an exchange legitimately be
# shut" -- about nine calendar days for the A-share Spring Festival.
CLOSE_MAX_AGE_DAYS = 14

SECONDS_PER_DAY = 86_400


def close_within_window(age_seconds: int) -> bool:
    """Whether a settled close is recent enough to be a mark at all.

    The day rule itself, named because two callers need it and only one of them has
    an exchange to hand: `freshness` below, and the tier choice in
    `services/market.price_points`, which decides between an unusable close and an
    unusable minute bar. A second copy of this comparison is the shape this codebase
    has been bitten by four times, so there is one.
    """
    return age_seconds // SECONDS_PER_DAY <= CLOSE_MAX_AGE_DAYS


def freshness(
    age_seconds: int | None,
    *,
    source: str = LIVE,
    stale_after: int,
    unavailable_after: int,
) -> str:
    """The one age rule, parameterised by the caller's own thresholds.

    Two callers with two tolerances -- the display tables and the alert tables --
    but one ladder and, crucially, one day rule for a close. A second copy of the
    day rule is the shape this codebase has been bitten by four times.

    `age_seconds is None` means there is no price and returns MISSING rather than
    raising: absence is an ordinary answer. A negative age reads FRESH; the
    streamer already drops ticks more than 60 seconds ahead of now, and clock skew
    inside that window is not something a display rule should editorialise about.
    """
    if age_seconds is None:
        return MISSING
    if source == DAILY_CLOSE:
        # A close is never FRESH, whatever the clock says.
        return STALE if close_within_window(age_seconds) else UNAVAILABLE
    if age_seconds > unavailable_after:
        return UNAVAILABLE
    if age_seconds > stale_after:
        return STALE
    return FRESH


def display_freshness(exchange: str, age_seconds: int | None, *, source: str = LIVE) -> str:
    """Which of the four display states a price of this age is in.

    The default source is LIVE, which is the strict tick answer, so a caller that
    forgets to pass one fails safe.
    """
    return freshness(
        age_seconds,
        source=source,
        stale_after=display_max_age_seconds(exchange),
        unavailable_after=DISPLAY_UNAVAILABLE_AFTER_SECONDS,
    )


def age_phrase(
    source: str, as_of: datetime, age_seconds: int, exchange: str, threshold: int
) -> str:
    """How old a price is, in the terms its own source makes meaningful.

    "86400s old, past the 600s threshold for XNAS" is arithmetically true of
    yesterday's close and tells a reader nothing: a close is not late, it is
    settled. What they need is which session it is the close of. Both the
    valuation reason strings and the quote reason strings read this, so a page
    and a tool result cannot describe the same price differently.
    """
    if source == DAILY_CLOSE:
        return f"the close of {as_of.date().isoformat()}"
    return f"{age_seconds}s old, past the {threshold}s threshold for {exchange}"


def too_old_phrase(source: str, as_of: datetime, age_seconds: int, unavailable_after: int) -> str:
    """Why a price cannot be presented as current at all.

    A separate sentence from `age_phrase` because it must quote a different number:
    the threshold that *refused* the row, not the one that would merely have greyed
    it. Naming the stale threshold in a refusal sends a reader to the wrong
    constant.
    """
    if source == DAILY_CLOSE:
        return f"the close of {as_of.date().isoformat()}, more than {CLOSE_MAX_AGE_DAYS} days ago"
    return f"{age_seconds}s old, past the {unavailable_after}s mark"


# **Trading sessions**, not calendar days, since Unit 26b. How many sessions may
# lie strictly after a reference bar before the reference is treated as absent
# and the drawdown becomes INSUFFICIENT_DATA rather than a number.
#
# The unit is the change; the number follows from it. `REFERENCE_MAX_AGE_DAYS`
# was fourteen calendar days, and fourteen was never a tolerance for a broken
# poller -- it was the length of the longest closure an exchange could
# legitimately take, spent entirely on making sure a holiday was not mistaken
# for a failure. Shanghai over Spring Festival week is five weekdays and zero
# sessions, so under the old unit the whole budget went on the confound and
# nothing was left for the thing being guarded against.
#
# Counting sessions removes the confound, so the number can be set from the
# failure instead: `daily_bars` runs once a night, so this is how many
# consecutive nightly runs may deliver nothing before the reference stops being
# one. Three is a broken feed rather than a blip -- and `ingest_poll.CATCHUP_DAYS`
# is seven, so a poller that comes back inside its own catch-up window repairs
# the reference and the alerts resume on their own.
#
# Deliberately not shared with CLOSE_MAX_AGE_DAYS above. They gate different
# actions, either may move alone, and they are now not even in the same unit.
REFERENCE_MAX_MISSED_SESSIONS = 3
