"""The two threshold tables, and the assertion that they stay two.

Block 03 is explicit that the alert-side and display-side tables must not be
mixed. That is the kind of rule a refactor breaks with the best intentions -- one
table and a multiplier looks tidier and reads as a simplification -- so the
separation is asserted rather than only written down.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain import staleness
from app.domain.types import DAILY_CLOSE, LIVE

CRYPTO_DISPLAY = 300
NASDAQ_DISPLAY = 600


def test_the_display_table_is_more_lenient_than_the_alert_table_everywhere():
    """The whole reason there are two.

    Showing a five-minute-old price to a reader who can see the label costs
    nothing. Firing an email off one is a false alarm. Same data, opposite
    tolerance -- so if any exchange ever had the display threshold at or below the
    alert threshold, one of the two tables would have stopped meaning what it says.
    """
    for exchange, alert in staleness.ALERT_MAX_AGE_SECONDS.items():
        display = staleness.DISPLAY_MAX_AGE_SECONDS[exchange]
        assert display > alert, f"{exchange}: display {display}s must exceed alert {alert}s"


def test_the_two_tables_cover_the_same_exchanges():
    """A gap on either side falls back to a default, and the defaults differ.

    So an exchange present in one table and missing from the other would silently
    get a hand-written threshold on one side and a fallback on the other, which is
    the mixing the design forbids arrived at by omission.
    """
    assert set(staleness.ALERT_MAX_AGE_SECONDS) == set(staleness.DISPLAY_MAX_AGE_SECONDS)


def test_the_two_defaults_fail_in_opposite_directions():
    """The asymmetry is deliberate and is easy to "fix" by mistake.

    An unknown exchange gets the strictest alert threshold -- a missed email is
    better than one fired off a price nobody can vouch for -- and the most lenient
    display threshold, because failing strict there means hiding a number we have
    from someone who asked for it, over a missing config entry.
    """
    assert staleness.DEFAULT_ALERT_MAX_AGE_SECONDS == min(
        staleness.ALERT_MAX_AGE_SECONDS.values()
    )
    assert staleness.DEFAULT_DISPLAY_MAX_AGE_SECONDS == max(
        staleness.DISPLAY_MAX_AGE_SECONDS.values()
    )


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (0, staleness.FRESH),
        (CRYPTO_DISPLAY - 1, staleness.FRESH),
        (CRYPTO_DISPLAY, staleness.FRESH),
        (CRYPTO_DISPLAY + 1, staleness.STALE),
        (staleness.DISPLAY_UNAVAILABLE_AFTER_SECONDS, staleness.STALE),
        (staleness.DISPLAY_UNAVAILABLE_AFTER_SECONDS + 1, staleness.UNAVAILABLE),
    ],
)
def test_the_display_boundaries_are_inclusive_at_the_threshold(age: int, expected: str):
    """A price exactly at the threshold is still fresh.

    Stated as a test because "greater than" and "greater than or equal" are one
    character apart and the difference is invisible in any output.
    """
    assert staleness.display_freshness("CRYPTO", age) == expected


def test_no_price_is_missing_and_not_stale():
    """Absent and old are different claims and lead to different sentences.

    "No price for this instrument" versus "last known 61,251 at 14:52". Collapsing
    them would make an instrument nobody streams indistinguishable from a feed
    that died an hour ago -- one is a configuration gap, the other is an incident.
    """
    assert staleness.display_freshness("CRYPTO", None) == staleness.MISSING


def test_an_unknown_exchange_gets_the_lenient_display_default():
    assert staleness.display_max_age_seconds("XNOWHERE") == (
        staleness.DEFAULT_DISPLAY_MAX_AGE_SECONDS
    )
    assert staleness.display_freshness("XNOWHERE", NASDAQ_DISPLAY + 1) == staleness.FRESH


def test_a_future_dated_price_reads_as_fresh_rather_than_as_an_error():
    """The streamer already drops ticks more than 60s ahead of now.

    Whatever clock skew survives that is inside a minute, and a display rule
    editorialising about it would turn a harmless clock difference into a visible
    anomaly on the page.
    """
    assert staleness.display_freshness("CRYPTO", -5) == staleness.FRESH


def test_every_freshness_value_is_in_the_published_vocabulary():
    """The frontend maps these four to display classes, so the set is a contract."""
    assert set(staleness.DISPLAY_FRESHNESS) == {
        staleness.FRESH,
        staleness.STALE,
        staleness.UNAVAILABLE,
        staleness.MISSING,
    }


# -- the day rule for a settled close -------------------------------------------


def test_a_close_is_stale_rather_than_unavailable_or_fresh():
    """Three states asserted on one source, because the middle one is the whole
    point: a close within the window is shown, greyed, and *valued*."""
    day = staleness.SECONDS_PER_DAY

    assert staleness.display_freshness("XNAS", day, source=DAILY_CLOSE) == staleness.STALE
    assert staleness.display_freshness("XNAS", 0, source=DAILY_CLOSE) == staleness.STALE
    beyond = (staleness.CLOSE_MAX_AGE_DAYS + 1) * day
    assert staleness.display_freshness("XNAS", beyond, source=DAILY_CLOSE) == (
        staleness.UNAVAILABLE
    )


def test_both_sides_of_the_close_window(exchange="XNAS"):
    """A threshold tested on one side is a constant."""
    day = staleness.SECONDS_PER_DAY
    inside = staleness.CLOSE_MAX_AGE_DAYS * day
    outside = inside + day

    assert staleness.display_freshness(exchange, inside, source=DAILY_CLOSE) == staleness.STALE
    assert (
        staleness.display_freshness(exchange, outside, source=DAILY_CLOSE)
        == staleness.UNAVAILABLE
    )


def test_the_seconds_ladder_is_untouched_for_a_tick():
    """The regression that matters: the day rule must not leak into the tick path.
    A 24-hour-old tick is still unavailable."""
    day = staleness.SECONDS_PER_DAY

    assert staleness.display_freshness("XNAS", 0) == staleness.FRESH
    assert staleness.display_freshness("XNAS", 700) == staleness.STALE
    assert staleness.display_freshness("XNAS", day) == staleness.UNAVAILABLE


def test_the_default_source_is_the_strict_tick_answer():
    """A caller that forgets to pass a source gets the stricter reading, so the
    omission fails safe rather than quietly valuing an old price."""
    day = staleness.SECONDS_PER_DAY

    assert staleness.display_freshness("XNAS", day) == staleness.UNAVAILABLE
    assert staleness.display_freshness("XNAS", day, source=LIVE) == staleness.UNAVAILABLE


def test_an_absent_price_is_missing_whatever_the_source():
    assert staleness.display_freshness("XNAS", None, source=DAILY_CLOSE) == staleness.MISSING


def test_age_phrase_never_describes_a_close_in_seconds():
    at = datetime(2026, 8, 14, 23, 59, 59, tzinfo=UTC)

    close = staleness.age_phrase(DAILY_CLOSE, at, 300_000, "XNAS", 600)
    tick = staleness.age_phrase(LIVE, at, 700, "XNAS", 600)

    assert close == "the close of 2026-08-14"
    assert "s old" not in close
    assert tick == "700s old, past the 600s threshold for XNAS"


def test_a_refusal_quotes_the_threshold_that_refused_it():
    """Not the one that would merely have greyed the row. "past the 600s threshold"
    on a row refused at 3600s sends a reader to the wrong constant."""
    at = datetime(2026, 8, 14, 23, 59, 59, tzinfo=UTC)

    assert staleness.too_old_phrase(LIVE, at, 7315, 3600) == "7315s old, past the 3600s mark"
    assert staleness.too_old_phrase(DAILY_CLOSE, at, 7315, 3600) == (
        f"the close of 2026-08-14, more than {staleness.CLOSE_MAX_AGE_DAYS} days ago"
    )

