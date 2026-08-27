"""Which venues this build can actually serve an instrument on, as a closed table.

A venue is admissible when this build has a **provider** for it, which is narrower
than either existing set of exchanges: `domain/staleness`'s two threshold tables and
`calendar_data.VALID_THROUGH` cover different keys and neither answers this question.
`XSHG` and `XSHE` are excluded because AkShare has no code, so an A-share instrument
would be a row with no source, permanently `INSUFFICIENT_DATA`. See
`dependencies.md`, "An instrument somebody added".

Two tests keep the table honest rather than trusting it: every key has an entry in
both staleness tables and is either continuous or inside `VALID_THROUGH`, and every
`src` it names is a member of `types.MARKET_SOURCES` -- a provider name spelled here
and nowhere else is a second name for a provider.
"""

from __future__ import annotations

from dataclasses import dataclass

# Every reason a venue, an asset class or a currency can refuse a create, as a closed
# set a bilingual page can word and a caller can switch on exhaustively. Spliced into
# `services/instruments.CREATE_OUTCOMES`, so a rule added here cannot arrive at a
# reader as a sentence nobody wrote.
UNKNOWN_VENUE = "unknown_venue"
WRONG_ASSET_CLASS = "wrong_asset_class"
WRONG_CURRENCY = "wrong_currency"
VENUE_REFUSALS = (UNKNOWN_VENUE, WRONG_ASSET_CLASS, WRONG_CURRENCY)


@dataclass(frozen=True, slots=True)
class Venue:
    """One admissible market, and everything a new instrument on it inherits.

    `stream_src` and `bar_src` are two fields because they write different tables --
    `minute_bar` from the tick feed, `daily_bar` from the REST source -- and an
    instrument carrying one of each is the normal case.
    `tests/contract/test_instrument_aliases.py` states that so nobody "fixes" it.
    """

    exchange: str
    asset_classes: tuple[str, ...]
    currencies: tuple[str, ...]
    stream_src: str
    bar_src: str


# The four venues this build has a provider for.
#
# `XNAS`, `XNYS` and `ARCX` share both sources -- one Finnhub websocket covers all
# three, one Alpaca key serves the consolidated tape -- but stay three entries because
# the exchange is what `staleness` and `market_clock` key on.
#
# `CRYPTO` carries two currencies because the quote asset is a property of the pair
# rather than of the market: `BTCUSDT` is recorded in USD and `BTCEUR` in EUR, on the
# same venue and the same feed. Deriving it from the symbol suffix needs a quote-asset
# table and then a guess for the next stablecoin, and a wrong guess is a position
# denominated in a currency nobody chose.
VENUES: dict[str, Venue] = {
    "XNAS": Venue("XNAS", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "XNYS": Venue("XNYS", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "ARCX": Venue("ARCX", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "CRYPTO": Venue("CRYPTO", ("crypto",), ("USD", "EUR"), "binance", "binance_rest"),
}

# Ordered, so the wire bytes of the venue list do not depend on dict iteration.
VENUE_NAMES = tuple(sorted(VENUES))

# Every stream source a venue can hand out. Derived rather than written, so a fifth
# venue on a third feed cannot be added without this following.
STREAM_SRCS = frozenset(venue.stream_src for venue in VENUES.values())


def admissible_currencies() -> tuple[str, ...]:
    """Every currency some venue admits, sorted.

    Its consumer is the **account** form, which is a step removed from this module's
    subject: an account denominated in a currency no venue admits is a scope no
    instrument can go into. Sorted for the reason `VENUE_NAMES` is.
    """
    return tuple(sorted({currency for venue in VENUES.values() for currency in venue.currencies}))


def check_admissible(exchange: str, asset_class: str, currency: str) -> str | None:
    """Which member of `VENUE_REFUSALS` refuses this instrument, or None if none does.

    The venue is asked about first, because the other two questions are meaningless
    without one: `XSHG` gets `unknown_venue` and not a complaint about its currency.
    """
    venue = VENUES.get(exchange)
    if venue is None:
        return UNKNOWN_VENUE
    if asset_class not in venue.asset_classes:
        return WRONG_ASSET_CLASS
    if currency not in venue.currencies:
        return WRONG_CURRENCY
    return None


def aliases_for(exchange: str, symbol: str, *, streamed: bool) -> tuple[tuple[str, str], ...]:
    """The `(src, provider_symbol)` rows a new instrument on this venue gets.

    The provider symbol is the display symbol, true of all 24 seeded alias rows, and
    stated here rather than asked of a caller because a `provider_symbol` field is a
    field that can disagree with the symbol the product shows.

    `streamed=False` gives the bar source alone. That is not a fallback but the choice
    migration 025 made by hand for `SPY`: a benchmark needs a history and not a live
    tick, and feeding it would spend a symbol of a capped quota on a series no page
    reads.

    A venue this module does not admit raises rather than returning an empty tuple,
    which would be an instrument with no source -- the state `check_admissible` refuses,
    arriving through a different door.
    """
    venue = VENUES.get(exchange)
    if venue is None:
        raise ValueError(f"no provider for venue {exchange!r}; admissible: {VENUE_NAMES}")
    rows = [(venue.bar_src, symbol)]
    if streamed:
        rows.append((venue.stream_src, symbol))
    return tuple(rows)
