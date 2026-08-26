"""Which venues this build can actually serve an instrument on, as a closed table.

Creating an `instrument` row is one INSERT. What makes it a decision is that three
separate things break **later and elsewhere** if the row is written unguarded, and none
of them is caught by anything that runs at write time. This module owns the first, and
it is the one that looked like it already existed.

## "The closed set of exchanges" was two sets that disagree

`ARCHITECTURE.md` reads as though there were one. There are two, and neither is it:

- `domain/staleness` keys both threshold tables on `{XNYS, XNAS, ARCX, CRYPTO, XSHG, XSHE}`
- `domain/calendar_data.VALID_THROUGH` covers `{ARCX, XHKG, XNAS, XNYS, XSHG}`

`XSHE` has thresholds and no captured calendar; `XHKG` has a calendar and no thresholds;
`CRYPTO` is deliberately in neither calendar table because a 24/7 venue has no session
bounds, and `market_clock.is_continuous` answers for it first. An exchange missing from
the threshold tables silently takes the lenient display default -- a real price judged by
a rule nobody chose for it -- and one missing from the calendar refuses coverage by name.

So "is this venue admissible" cannot be asked of either table. It is asked here, and the
answer is narrower than both: a venue is admissible when this build has a **provider** for
it. `XSHG` and `XSHE` are excluded for that reason and not for a calendar one -- AkShare
has no module, no dependency and no code, so an A-share instrument would be a row with no
source, priced by nothing, permanently `INSUFFICIENT_DATA`.

Two tests keep the table honest rather than trusting it: every key has an entry in both
staleness tables and is either continuous or inside `VALID_THROUGH`, and every `src` it
names is a member of `types.MARKET_SOURCES`. The second matters more than it looks -- a
provider name spelled here and nowhere else is a second name for a provider, which is the
defect class this codebase has been bitten by four times.

## The aliases are derived, never typed

A venue names its stream source and its bar source, so a create has no `src` field for a
caller to contradict the venue with. The provider symbol is the display symbol at every
seeded row of `instrument_alias` across both feeds and both bar sources, so that is
derived too.

## The currencies are a set per venue, and the set is measured

US venues quote in USD and there is nothing to choose. `CRYPTO` is the one that cannot be
derived: `BTCUSDT` is recorded in USD and `BTCEUR` in EUR, both on the same venue and the
same feed, so the quote asset is a property of the pair rather than of the market.

Deriving it from the symbol's suffix was the alternative and is not taken. It needs a
quote-asset table -- `USDT` to USD, `USDC` to USD, and then a guess for the next
stablecoin -- and a wrong guess is a position denominated in a currency nobody chose,
which `value_positions` would then convert at a rate for a different asset. A closed set
per venue makes the wrong answer *reachable* (somebody may still record BTCEUR as USD) but
never *silent*, and nothing in this build knows what Binance quotes a pair in, so the limit
is real and is named rather than papered over.

`tests/contract/test_instrument_write.py` asserts every seeded instrument's
`(exchange, currency)` pair is admitted here, so the sets follow the data rather than the
data being trimmed to fit them.
"""

from __future__ import annotations

from dataclasses import dataclass

# Every reason a venue, an asset class or a currency can refuse a create, as a closed set.
#
# Tokens rather than prose because the page rendering them is bilingual, and because a
# caller has to be able to switch on them exhaustively. Same shape as
# `ledger.ENTRY_REFUSALS`, and spliced into `services/instruments.CREATE_OUTCOMES` the same
# way, so a rule added here cannot arrive at a reader as a sentence nobody wrote.
UNKNOWN_VENUE = "unknown_venue"
WRONG_ASSET_CLASS = "wrong_asset_class"
WRONG_CURRENCY = "wrong_currency"
VENUE_REFUSALS = (UNKNOWN_VENUE, WRONG_ASSET_CLASS, WRONG_CURRENCY)


@dataclass(frozen=True, slots=True)
class Venue:
    """One admissible market, and everything a new instrument on it inherits.

    `stream_src` and `bar_src` are separate fields and not one, because they write
    different tables -- `minute_bar` from the tick feed and `daily_bar` from the REST
    source -- and an instrument carrying one of each is the normal case rather than a
    collision. `tests/contract/test_instrument_aliases.py` states that as a test so
    nobody "fixes" it.
    """

    exchange: str
    asset_classes: tuple[str, ...]
    currencies: tuple[str, ...]
    stream_src: str
    bar_src: str


# The four venues this build has a provider for.
#
# `XNAS`, `XNYS` and `ARCX` share both sources: one Finnhub websocket covers all three and
# one Alpaca key serves the consolidated tape. They are three entries rather than one
# because the exchange is what `staleness` and `market_clock` key on, so collapsing them
# would put a venue on the wire that neither of those tables knows.
VENUES: dict[str, Venue] = {
    "XNAS": Venue("XNAS", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "XNYS": Venue("XNYS", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "ARCX": Venue("ARCX", ("equity", "etf"), ("USD",), "finnhub_ws", "alpaca"),
    "CRYPTO": Venue("CRYPTO", ("crypto",), ("USD", "EUR"), "binance", "binance_rest"),
}

# Ordered, so the wire bytes of the venue list do not depend on dict iteration.
VENUE_NAMES = tuple(sorted(VENUES))

# Every stream source a venue can hand out. Derived rather than written, so a fifth venue
# on a third feed cannot be added without this following.
STREAM_SRCS = frozenset(venue.stream_src for venue in VENUES.values())


def admissible_currencies() -> tuple[str, ...]:
    """Every currency some venue admits, sorted.

    Derived from `VENUES` rather than written down, the same discipline `STREAM_SRCS`
    follows: a fifth venue in a new currency cannot be added without this following it.

    Its consumer is the **account** form, which is a step removed from this module's
    subject and worth explaining. `account.base_currency` is what an account is
    denominated in, and an account denominated in a currency no venue admits is an
    account no instrument can go into -- so the set of currencies an instrument may
    carry is exactly the set an account may be opened in. Offering more would be
    offering a scope that can hold nothing.

    Sorted, so the wire bytes of the form's own vocabulary do not depend on set
    iteration order -- the reason `VENUE_NAMES` is sorted, one layer up.
    """
    return tuple(sorted({currency for venue in VENUES.values() for currency in venue.currencies}))


def check_admissible(exchange: str, asset_class: str, currency: str) -> str | None:
    """Which member of `VENUE_REFUSALS` refuses this instrument, or None if none does.

    Pure, and the order is deliberate: the venue is asked about first, because the other
    two questions are meaningless without one. A caller naming `XSHG` gets
    `unknown_venue` and not a complaint about its currency -- the venue is the thing to
    fix and the currency would have been fine.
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

    The provider symbol is the display symbol, which is true of all 24 seeded alias rows
    across both feeds and both bar sources. Stated here once rather than asked of a
    caller, because a `provider_symbol` field is a field that can disagree with the
    symbol the rest of the product shows.

    `streamed=False` gives the bar source alone, and that is not a fallback -- it is the
    decision migration 025 had to make by hand for `SPY`: a benchmark needs a history and
    not a live tick, and adding it to the feed would spend a symbol of a capped quota on a
    series no page reads. Making it a parameter is what stops the next such instrument
    being argued about in a migration comment.

    A venue this module does not admit raises rather than returning nothing. An empty
    tuple would be an instrument with no source at all, which is exactly the state
    `check_admissible` exists to refuse, arriving through a different door.
    """
    venue = VENUES.get(exchange)
    if venue is None:
        raise ValueError(f"no provider for venue {exchange!r}; admissible: {VENUE_NAMES}")
    rows = [(venue.bar_src, symbol)]
    if streamed:
        rows.append((venue.stream_src, symbol))
    return tuple(rows)
