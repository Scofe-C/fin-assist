"""The venue table, checked against the four tables that have to agree with it.

Pure, and it is the half of Unit 40's first gate that needs no database. What it asserts
is that a venue this build will create an instrument on is a venue every other module can
already answer for -- because the failure of a venue table is never that it refuses too
much. It is that it admits a market whose prices are then judged by a default nobody
chose, or whose calendar coverage refuses by name for the life of the instrument.
"""

from __future__ import annotations

import pytest

from app.domain import market_clock
from app.domain.calendar_data import VALID_THROUGH
from app.domain.staleness import ALERT_MAX_AGE_SECONDS, DISPLAY_MAX_AGE_SECONDS
from app.domain.types import MARKET_SOURCES
from app.domain.venues import (
    STREAM_SRCS,
    VENUE_NAMES,
    VENUE_REFUSALS,
    VENUES,
    aliases_for,
    check_admissible,
)


@pytest.mark.parametrize("exchange", VENUE_NAMES)
def test_every_venue_has_both_staleness_thresholds(exchange: str):
    """An exchange missing from either table takes the lenient default silently.

    `DEFAULT_DISPLAY_MAX_AGE_SECONDS` is the **max** of the table and
    `DEFAULT_ALERT_MAX_AGE_SECONDS` the **min**, so a venue that falls through gets the
    most forgiving display rule and the strictest alerting one -- neither of them chosen
    for it, and neither visible anywhere.
    """
    assert exchange in ALERT_MAX_AGE_SECONDS
    assert exchange in DISPLAY_MAX_AGE_SECONDS


@pytest.mark.parametrize("exchange", VENUE_NAMES)
def test_every_venue_is_continuous_or_has_a_captured_calendar(exchange: str):
    """Two ways to be answerable about sessions, and a venue needs one of them.

    `CRYPTO` is deliberately absent from `VALID_THROUGH` -- a 24/7 market has no session
    bounds inside a UTC day -- and `market_clock.is_continuous` answers ahead of the
    table for it. Anything else has to be inside the capture, or `evaluability` refuses
    every rule on the instrument with `no_calendar_for_day` from the moment it exists.
    """
    assert market_clock.is_continuous(exchange) or exchange in VALID_THROUGH


@pytest.mark.parametrize("exchange", VENUE_NAMES)
def test_every_source_a_venue_names_is_a_recognised_provider(exchange: str):
    """`domain/types.MARKET_SOURCES` is the allowlist and this is downstream of it.

    A `src` spelled here and nowhere else is a **second name for a provider**, which is
    the defect class `ARCHITECTURE.md` tracks four times over -- and this one would be
    invisible twice: `is_simulated` answers True for a name it does not recognise, so
    every price on the new instrument would be flagged as invented, and the alias would
    match no fetcher, so no price would arrive to be flagged.
    """
    venue = VENUES[exchange]
    assert venue.stream_src in MARKET_SOURCES
    assert venue.bar_src in MARKET_SOURCES


@pytest.mark.parametrize("exchange", VENUE_NAMES)
def test_a_venues_two_sources_are_never_the_same(exchange: str):
    """They write different tables -- `minute_bar` from the tick feed, `daily_bar` from
    the REST source -- and one src doing both would make `latest_daily(src=...)` and the
    minute-bar provenance answer about each other."""
    venue = VENUES[exchange]
    assert venue.stream_src != venue.bar_src


@pytest.mark.parametrize("exchange", VENUE_NAMES)
def test_a_venue_offers_at_least_one_asset_class_and_one_currency(exchange: str):
    """An empty tuple would be a venue on the wire that refuses every create -- a control
    whose activation cannot succeed, which this repo has refused twice already."""
    venue = VENUES[exchange]
    assert venue.asset_classes
    assert venue.currencies
    for code in venue.currencies:
        assert len(code) == 3 and code.isupper()


def test_the_venue_names_are_sorted_and_complete():
    """The wire order comes from here, so it must not depend on dict iteration."""
    assert VENUE_NAMES == tuple(sorted(VENUES))


def test_the_a_share_venues_are_absent_and_the_reason_is_a_provider():
    """XSHG and XSHE key both staleness tables and XSHG has a captured calendar, so
    neither is excluded for the reasons above. They are excluded because **AkShare has no
    module, no dependency and no code** -- an A-share instrument would be a row with no
    source, priced by nothing, permanently INSUFFICIENT_DATA.

    Written as a test so the exclusion is a decision somebody has to undo deliberately
    rather than a gap somebody fills by adding a dict entry.
    """
    assert "XSHG" not in VENUES
    assert "XSHE" not in VENUES
    assert "XSHG" in ALERT_MAX_AGE_SECONDS
    assert "XSHG" in VALID_THROUGH


def test_stream_srcs_is_derived_and_not_written():
    assert STREAM_SRCS == {venue.stream_src for venue in VENUES.values()}


class TestAdmissibility:
    def test_a_known_venue_with_a_matching_class_and_currency_passes(self):
        assert check_admissible("XNAS", "equity", "USD") is None
        assert check_admissible("CRYPTO", "crypto", "EUR") is None

    def test_a_venue_with_no_provider_is_refused_first(self):
        """The order is deliberate: the venue is the thing to fix, and complaining about
        a currency that would have been fine sends somebody the wrong way."""
        assert check_admissible("XSHG", "equity", "CNY") == "unknown_venue"

    def test_an_asset_class_the_venue_does_not_carry_is_refused(self):
        assert check_admissible("XNAS", "crypto", "USD") == "wrong_asset_class"
        assert check_admissible("CRYPTO", "equity", "USD") == "wrong_asset_class"

    def test_a_currency_the_venue_does_not_quote_is_refused(self):
        """The one gate that is a *set* rather than a derivation, because on CRYPTO the
        quote asset is a property of the pair: BTCUSDT is recorded in USD and BTCEUR in
        EUR, on one venue and one feed."""
        assert check_admissible("XNAS", "equity", "EUR") == "wrong_currency"
        assert check_admissible("CRYPTO", "crypto", "GBP") == "wrong_currency"

    def test_every_refusal_is_in_the_closed_set(self):
        produced = {
            check_admissible("XSHG", "equity", "CNY"),
            check_admissible("XNAS", "crypto", "USD"),
            check_admissible("XNAS", "equity", "EUR"),
        }
        assert produced == set(VENUE_REFUSALS)


class TestAliases:
    def test_a_streamed_instrument_gets_the_bar_source_and_exactly_one_feed(self):
        rows = aliases_for("XNAS", "TSLA", streamed=True)
        assert set(rows) == {("alpaca", "TSLA"), ("finnhub_ws", "TSLA")}
        feeds = [src for src, _ in rows if src in STREAM_SRCS]
        assert feeds == ["finnhub_ws"]

    def test_an_unstreamed_instrument_gets_the_bar_source_alone(self):
        """Migration 025's `SPY` decision, made a parameter. A benchmark needs a history
        and not a live tick, and spending a capped symbol on a series no page reads is
        the wrong trade."""
        rows = aliases_for("ARCX", "IVV", streamed=False)
        assert rows == (("alpaca", "IVV"),)
        assert not [src for src, _ in rows if src in STREAM_SRCS]

    def test_the_provider_symbol_is_the_display_symbol(self):
        """True of all 24 seeded alias rows across both feeds and both bar sources, and
        asserted rather than left implicit: a `provider_symbol` field on the form would
        be a field that can disagree with the symbol the rest of the product shows."""
        for src, provider_symbol in aliases_for("CRYPTO", "SOLUSDT", streamed=True):
            assert provider_symbol == "SOLUSDT", src

    def test_a_venue_with_no_provider_raises_rather_than_returning_nothing(self):
        """An empty tuple would be an instrument with no source at all -- the exact state
        `check_admissible` exists to refuse, arriving through a different door."""
        with pytest.raises(ValueError, match="no provider"):
            aliases_for("XSHG", "600519", streamed=True)
