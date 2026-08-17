"""The two threshold tables, and the assertion that they stay two.

Block 03 is explicit that the alert-side and display-side tables must not be
mixed. That is the kind of rule a refactor breaks with the best intentions -- one
table and a multiplier looks tidier and reads as a simplification -- so the
separation is asserted rather than only written down.
"""

from __future__ import annotations

import pytest

from app.domain import staleness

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
