"""A simulated price must never be indistinguishable from an observed one.

The adversarial tests for the defence added in the provenance unit. ARCHITECTURE's
cross-block table requires one to land with any new defence, and this one guards the
LLM boundary, so it gets its own file rather than a few cases scattered across three.

## The defect these exist for

`compose.dev.yml` defaults `STREAM_SOURCE` to `replay`, which is right -- CI makes no
network calls and a fresh clone must come up with no credential. Redis stored the
writer's name beside every price. And `services/market` built each live point as
`PricePoint(price=..., as_of=..., source=LIVE)`, dropping `stored.src` at that one
line, so the wire said `price_source: "live"` for a hand-written fixture and for a
real exchange tick alike.

Measured on 2026-08-18 with the US session open: the board showed AAPL at 189.80
against a live 310.69, JPM at 205.00 against 360.36 -- every equity wrong by 14 to 43
percent, every row `freshness: fresh` with an age of a few seconds, and no marker of
any kind.

It reaches `numeric_verify`, which is why it is a correctness defect and not a
cosmetic one. A tool result carrying fixture prices stamped `as_of: now` is internally
consistent, so verification passes it: that check exists to stop a *model* inventing
figures and cannot see figures the *data layer* invented. The data layer therefore has
to say so itself, which is `data_quality.simulated`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.domain.types import (
    DAILY_CLOSE,
    LAST_BAR,
    LIVE,
    MARKET_SOURCES,
    InstrumentRef,
    Position,
    PricePoint,
    is_simulated,
)
from app.domain.valuation import FxTable, StalePolicy, value_positions
from app.services.market import DataQuality, Quote
from app.services.stream_sources import replayed_src

NOW = datetime(2026, 8, 18, 15, 0, tzinfo=UTC)

AAPL = InstrumentRef(1, "AAPL", "XNAS", "USD")
BTC = InstrumentRef(2, "BTCUSDT", "CRYPTO", "USD")


def held(instrument_id: int) -> Position:
    return Position(
        instrument_id=instrument_id,
        quantity=Decimal("10"),
        avg_cost=Decimal("100"),
        realized_pnl=Decimal(0),
        total_fees=Decimal(0),
        first_acquired=date(2026, 1, 5),
        last_txn_date=date(2026, 6, 5),
    )


def point(provider: str | None, *, age_seconds: int = 0, source: str = LIVE) -> PricePoint:
    return PricePoint(
        price=Decimal("190"),
        as_of=NOW - timedelta(seconds=age_seconds),
        source=source,
        provider=provider,
    )


# -- the allowlist ---------------------------------------------------------------

def test_a_recognised_market_feed_is_not_simulated():
    for name in sorted(MARKET_SOURCES):
        assert not is_simulated(name), f"{name} is a real feed"


def test_every_provider_this_build_can_fetch_from_is_on_the_allowlist():
    """The check that would have caught Unit 19's miss, and it is not a duplicate.

    The test above iterates the allowlist and can only pass; this one iterates the
    **providers** and fails when one is absent. Alpaca's three years of real
    consolidated-tape closes came back marked `simulated` on the rendered page, because
    adding a provider means touching two files and only one of them fails loudly.

    Deliberately reads the registries rather than a literal list: a fourth bar source or a
    second stream source has to appear in one of them to be reachable at all.
    """
    from app.providers import alpaca, binance, binance_rest, finnhub, frankfurter

    reachable = {
        # The two stream providers publish `name` on the class; the three REST modules
        # publish `NAME` at module level. Both spellings are read here rather than
        # normalised, because a normaliser would silently skip a provider that used
        # neither.
        finnhub.FinnhubQuoteProvider.name,
        binance.BinanceQuoteProvider.name,
        binance_rest.NAME,
        frankfurter.NAME,
        alpaca.NAME,
    }
    missing = sorted(reachable - MARKET_SOURCES)
    assert not missing, (
        f"{missing} can write prices and would be reported as simulated. Add the name to "
        "MARKET_SOURCES -- over-warning is the safe half, and it still teaches a reader to "
        "ignore the marker"
    )


def test_anything_not_on_the_allowlist_is_simulated():
    """An allowlist rather than a list of the fake ones, and this is the direction that
    makes it the right choice.

    A denylist fails toward hiding the defect: a new test writer, a fixture, or a typo
    in a real provider's name would all be absent from it and so read as real. Here a
    genuinely new market feed reads as simulated until it is named, which over-warns --
    the safe half. Same reasoning as `KNOWN_MODELS` being curated rather than a prefix
    test.
    """
    for name in ("replay", "replay:dev.jsonl", "e2e", "none", "finnhub", "binance_ws", ""):
        assert is_simulated(name), f"{name!r} is not a known market feed"


def test_an_unknown_provider_is_simulated_rather_than_assumed_real():
    """Not knowing where a price came from is not evidence it came from an exchange.
    Absence is not zero here either, and this is the case a `None` default reaches."""
    assert is_simulated(None)
    assert PricePoint(
        price=Decimal("190"), as_of=NOW, source=LIVE
    ).simulated, "a point built with no provider must not claim to be a market price"


def test_a_near_miss_on_a_real_name_does_not_pass():
    """The typo case, which is the one a denylist waves through. `finnhub` without the
    `_ws` is not the provider's `name`, and reading it as real would be a silent
    downgrade of this whole defence."""
    assert "finnhub_ws" in MARKET_SOURCES
    assert is_simulated("finnhub")
    assert is_simulated("Finnhub_WS"), "the comparison is exact, not case-folded"


# -- the replay path marks its own output ----------------------------------------

def test_a_replayed_capture_does_not_keep_the_real_providers_name():
    """`ReplayTickSource` takes the `src` a fixture *claims*, and a recording captured
    from a live endpoint claims the real provider's name. Replaying one would put
    `finnhub_ws` into Redis for a price emitted onto a clock it never saw -- which is
    the original defect wearing a better disguise, because the allowlist would pass it.
    """
    assert replayed_src("finnhub_ws") == "replay:finnhub_ws"
    assert is_simulated(replayed_src("finnhub_ws"))
    # And the real name survives inside it, because which recording a price came from
    # is worth having in a log.
    assert "finnhub_ws" in replayed_src("finnhub_ws")


def test_marking_a_replayed_src_is_idempotent():
    """A source that already says it is synthetic is not prefixed twice, or the value
    grows every time it passes through and stops matching anything a reader greps."""
    assert replayed_src("replay") == "replay"
    assert replayed_src("replay:dev.jsonl") == "replay:dev.jsonl"
    assert replayed_src(replayed_src("finnhub_ws")) == "replay:finnhub_ws"


# -- the field a model reads -----------------------------------------------------

def test_a_fresh_simulated_price_is_reported_even_though_nothing_is_stale():
    """**The defect, stated as a test.** This is the state that was invisible.

    A replayed fixture is emitted onto the current clock, so it is `fresh`, `live`, and
    seconds old -- every signal the wire carried said "a real market tick arrived just
    now". Measured against the running stack: nine rows `fresh`/`live` with ages of 2
    to 16 seconds, `stale: ['BTCEUR']`, and every one of the ten prices invented.

    `stale` and `simulated` are therefore nothing like each other, and asserting that
    they differ is the point: if `simulated` merely restated `stale` it would add no
    information in exactly the case that matters.
    """
    result = value_positions(
        {1: held(1), 2: held(2)},
        {1: AAPL, 2: BTC},
        {1: point("replay", age_seconds=3), 2: point("finnhub_ws", age_seconds=4)},
        FxTable({}),
        "USD",
        NOW,
        StalePolicy.for_display(),
    )

    assert result.stale == (), "precondition: both prices are fresh"
    assert result.simulated == ("AAPL",), "the fixture-priced row, and only it"


def test_a_row_with_no_price_at_all_is_not_called_simulated():
    """`missing` and "we have a number and it is invented" are different statements.

    A holding nothing has ever quoted has no figure to be wrong about, so listing it
    here would make the field mean "something is off with this row" -- which `freshness`
    already says, more precisely.
    """
    result = value_positions(
        {1: held(1)},
        {1: AAPL},
        {},
        FxTable({}),
        "USD",
        NOW,
        StalePolicy.for_display(),
    )

    assert result.rows[0].price is None
    assert result.rows[0].freshness == "missing"
    assert result.simulated == ()


def test_the_provider_travels_at_every_tier_not_just_the_live_one():
    """A stopped feed falls back to a minute bar and then to a settled close, and both
    of those have a `src` too. If only the live tier carried it, the fallback would
    quietly launder a fixture into an unattributed price -- and the fallback is what a
    reader sees precisely when something has gone wrong."""
    for source in (LIVE, LAST_BAR, DAILY_CLOSE):
        assert point("replay", source=source).simulated
        assert not point("finnhub_ws", source=source).simulated


# -- the two derived flags cannot disagree ---------------------------------------

def test_quote_derives_simulated_rather_than_storing_it():
    """Same reason `Quote.stale` is derived from `freshness`: two fields that can
    disagree eventually do, and a quote reading `simulated: false` beside a `provider`
    of `replay:dev.jsonl` is a contradiction a model cannot resolve."""
    fake = Quote(
        display_symbol="AAPL", exchange="XNAS", currency="USD", price="190",
        as_of=NOW, freshness="fresh", source=LIVE, provider="replay",
    )
    real = Quote(
        display_symbol="AAPL", exchange="XNAS", currency="USD", price="190",
        as_of=NOW, freshness="fresh", source=LIVE, provider="finnhub_ws",
    )

    assert fake.simulated and not real.simulated
    assert fake.as_json()["simulated"] is True
    assert real.as_json()["simulated"] is False
    # The boring half: a fresh real quote must not be flagged, or the warning becomes
    # noise and the first fix anyone reaches for is switching it off.
    assert real.as_json()["stale"] is False


def test_a_quote_with_no_price_asserts_nothing_about_a_market():
    """`provider` is None, so `simulated` is True -- and that is correct rather than a
    quirk: there is no observed price here, so no claim about a market is being made."""
    nothing = Quote(
        display_symbol="AAPL", exchange="XNAS", currency="USD", price=None,
        as_of=None, freshness="missing",
    )
    assert nothing.simulated


def test_the_envelope_lists_symbols_rather_than_a_boolean():
    """A flag tells a model something is wrong without telling it what to say, and half
    a portfolio simulated while the other half is live is the case that occurs -- it is
    what the running stack produced the moment one feed was real and the other was not.
    """
    dq = DataQuality(requested=3, answered=3, simulated=("AAPL", "MSFT"))
    assert dq.as_json()["simulated"] == ["AAPL", "MSFT"]
    assert dq.as_json()["stale"] == [], "independent of stale, and empty here"
