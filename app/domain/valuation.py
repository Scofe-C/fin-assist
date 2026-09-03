"""Value folded positions at a moment. Pure, zero I/O, Block 03 section 1.

`fold_positions` answers "what do I hold" from the ledger alone and needs no
market. This module answers "what is it worth", which needs a price per
instrument and a rate per currency -- and, far more often than not in a
half-built system, needs to say that it cannot.

## `policy` is a parameter, and that is the design

The same function serves two callers with opposite tolerances:

| caller | `on_stale` | behaviour |
|---|---|---|
| alerting | `exclude` | an old price is no price; low coverage becomes INSUFFICIENT_DATA |
| display / report / agent | `flag` | use the last known price, label it, show the reader both |

Two call sites, one arithmetic. Had the tolerance been a module constant, the
second caller would have needed a second implementation of the same sums, and
the two would have drifted -- which is the failure the "one calculation, three
consumers" rule exists to prevent.

## Where this refuses, and why refusing is the feature

Three things can stop a position being valued, and each is reported as itself
rather than as a zero:

  * **no price at all** -- Redis cold and no bar to fall back to
  * **a price too old to present as current** -- past
    `staleness.DISPLAY_UNAVAILABLE_AFTER_SECONDS`, or past the policy's own
    threshold when `on_stale='exclude'`
  * **no exchange rate** -- the instrument prices in a currency that is not the
    user's base currency and `fx_rate` has no rate for the pair

The third has no live consumer today: both seeded instruments and the seeded
user are USD, so it cannot fire. It is implemented and tested anyway, because
the alternative to refusing is converting at 1.0, and a portfolio silently
valued as though HKD were USD is wrong by a factor of about eight in a number
nothing downstream would question.

## Two totals that are never null, and one that often is

`total_cost`, `total_realized` and `total_fees` come out of the ledger and need
no market, so they are always computable and are not `Decimal | None`. Making
them optional would teach every consumer to defend against a `None` that cannot
happen, and the defence would eventually be a `or 0`.

`total_value` is `None` unless **every** position with a non-zero quantity was
valued. Not a partial sum: a partial sum rendered as "your portfolio is worth X"
is exactly the reading of a number that "missing is not zero" exists to stop, and
the per-row `market_value` fields are right there for a consumer that wants to
own that choice explicitly. `coverage_by_cost` says how much of the portfolio the
answer covers.

Each row carries **two** shares and they answer different questions. `weight` is a share
of market value and needs every holding priced. `cost_share` is a share of `total_cost` and
needs no market, so it survives partial coverage -- which is why the allocation block ships
in v1 and the charts do not. Neither is ever a share of a partial denominator.

`total_cost` has one honest limit: a position whose currency has no rate is left
out of it, so under mixed currencies it can be short by an amount nothing here can
state. `coverage_by_cost` goes `None` in exactly that case rather than dividing by a
denominator it knows is incomplete. Converting `total_realized` and `total_fees`
needs each transaction's own rate, which is `get_period_pnl`'s job.

`weight` follows `total_value`: `None` for every row when coverage is incomplete.
The alternative -- weighting against the priced subset -- produces "AAPL is 60% of
your portfolio" while 40% of it is unpriced, and that sentence is false in a way
the reader cannot detect.

## `as_of` is the oldest contributing price

Never `now()`, and never the newest. An answer is exactly as current as its
weakest input, and taking the maximum would let one fresh quote vouch for four
stale ones -- the same rule `services/market.py` already follows for the same
reason. Each row keeps its own `price_as_of`, so being conservative at the top
loses nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Literal

from app.domain import staleness
from app.domain.types import InstrumentRef, Position, PricePoint, is_simulated

_SCALE = Decimal("1E-18")
_DIVISION_PRECISION = 60

OnStale = Literal["exclude", "flag"]


def _divide(numerator: Decimal, denominator: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = _DIVISION_PRECISION
        return (numerator / denominator).quantize(_SCALE, rounding=ROUND_HALF_EVEN)


@dataclass(frozen=True, slots=True)
class FxConversion:
    """One rate and the date it was published for.

    The date is here rather than alongside because a rate without its date cannot
    be shown to anybody. A row reading `55,690.50 EUR` in one column and
    `1,291.24 USD` in another is not wrong, but it does not reconcile on its face,
    and the only thing that makes it legible is the rate and when that rate was
    true. Carrying them separately would mean a second lookup at the point of
    display, and a second lookup can disagree with the one the arithmetic used.

    `rate_date` is **None for the identity**, which is not a missing date: no
    conversion happened, so there is nothing to date. That is why a caller must ask
    `is_identity` rather than testing `rate == 1` -- a genuine EUR/USD rate of
    exactly 1.0000 is a rate somebody published, and treating it as "no conversion"
    would hide the one fact that explains the row.

    `src` is here for the same reason `rate_date` is, one step further along. Since
    migration 031 put `src` in `fx_rate`'s primary key, one pair on one date may have
    more than one published rate, and "which rate did this figure use" stops being
    answerable from the pair and the date alone. It is **None for the identity**, and
    also None where a reader has no need of it -- a rate carried forward across a
    weekend by `domain/series` is dated by the day it was published, and the source is
    the source of that publication.
    """

    rate: Decimal
    rate_date: date | None
    src: str | None = None

    @property
    def is_identity(self) -> bool:
        return self.rate_date is None


# The conversion from a currency to itself. Not a rate anybody published.
IDENTITY = FxConversion(rate=Decimal(1), rate_date=None)


# Which provider's rate wins when two have published the same pair for the same date,
# most preferred first.
#
# **A declared order rather than "the most recently fetched".** Both are deterministic
# on paper; only one of them is deterministic in fact. Taking the freshest `as_of` makes
# the answer depend on the order the poller happened to run, so the same database
# produces a different period P&L depending on which provider was polled last -- which
# is the row-order coin flip the wider key introduced, in slower motion and harder to
# notice.
#
# Frankfurter is alone here and is still written down, because a one-member tuple is
# where the next provider gets inserted deliberately. Adding one means choosing where it
# sits, which is a decision somebody makes once rather than a consequence of an
# `INSERT` order nobody chose.
#
# A source **not** in this tuple sorts last rather than raising: an unrecognised writer
# is a row somebody put in the table by hand, and losing to every declared source is the
# conservative answer. Two unrecognised sources then tie, and the reads break that tie on
# `src` itself so the answer is at least stable across two runs.
FX_SOURCES = ("frankfurter",)


@dataclass(frozen=True, slots=True)
class FxTable:
    """Rates for one valuation, keyed `(base, quote)`.

    A frozen mapping rather than a lookup function so `value_positions` stays
    pure and a test can state the whole rate environment as a literal. Loading it
    -- and choosing `rate_date`, which for a period P&L is the period's date and
    not today's -- belongs to `services/`.

    A same-currency conversion is 1 without needing a row, which is not a special
    case so much as the identity: `fx_rate` should never carry USD/USD, and a
    caller that had to seed one would be storing a tautology.
    """

    rates: Mapping[tuple[str, str], FxConversion]

    def rate(self, base: str, quote: str) -> FxConversion | None:
        if base == quote:
            return IDENTITY
        return self.rates.get((base, quote))


@dataclass(frozen=True, slots=True)
class StalePolicy:
    """How old a price may be, and what to do when it is older.

    `max_age` is seconds per exchange, matching `domain/staleness.py`. Block 03
    wrote `dict[str, timedelta]`; seconds is what the rest of the system already
    speaks, and one unit for one concept beats a more expressive type that has to
    be converted at every boundary.
    """

    max_age: Mapping[str, int]
    unavailable_after: int
    on_stale: OnStale
    default_max_age: int

    @classmethod
    def for_display(cls) -> StalePolicy:
        """Show an old price, labelled. What a page, a report or a tool wants."""
        return cls(
            max_age=staleness.DISPLAY_MAX_AGE_SECONDS,
            unavailable_after=staleness.DISPLAY_UNAVAILABLE_AFTER_SECONDS,
            on_stale="flag",
            default_max_age=staleness.DEFAULT_DISPLAY_MAX_AGE_SECONDS,
        )

    @classmethod
    def for_alerting(cls) -> StalePolicy:
        """An old price is no price. Stricter table, and it drops the row."""
        return cls(
            max_age=staleness.ALERT_MAX_AGE_SECONDS,
            unavailable_after=staleness.DISPLAY_UNAVAILABLE_AFTER_SECONDS,
            on_stale="exclude",
            default_max_age=staleness.DEFAULT_ALERT_MAX_AGE_SECONDS,
        )

    def threshold(self, exchange: str) -> int:
        return self.max_age.get(exchange, self.default_max_age)

    def verdict(self, exchange: str, age_seconds: int | None, *, source: str) -> str:
        """FRESH / STALE / UNAVAILABLE / MISSING under *this* policy's tolerance.

        The same ladder `display_freshness` uses, with this policy's thresholds
        substituted, so there is one age rule and one day rule in the codebase.
        Alerting gets its stricter answer for free: `for_alerting`'s table gives
        CRYPTO thirty seconds, and a daily close reads STALE whatever the clock
        says, so `on_stale='exclude'` drops it.
        """
        return staleness.freshness(
            age_seconds,
            source=source,
            stale_after=self.threshold(exchange),
            unavailable_after=self.unavailable_after,
        )


@dataclass(frozen=True, slots=True)
class PositionValuation:
    """One holding, priced or explicitly not.

    Every value field is `Decimal | None` and `None` never means zero. A row with
    `quantity` of zero is a different thing again: its `market_value` really is
    zero, because nothing times a price is nothing.

    `price_age_seconds` is the age that **decided** `freshness`, carried out rather
    than recomputed. `display_freshness` and `age_phrase` are already both given
    this integer, so exposing it adds a consumer and not a second definition -- a
    caller rendering "47m old" beside a reason string reading "2847s old, past the
    600s threshold for XNAS" would otherwise be two descriptions of one price, which
    is the shape this codebase has been bitten by four times.

    It is `None` exactly when there is no price to be the age of: no instrument row,
    or nothing ever cached. That is the missing-versus-zero rule -- an age of 0 would
    say the price arrived this instant.

    `fx_rate` and `fx_rate_date` are the conversion this valuation **actually used**,
    for the same reason and with the same discipline: they are read off the
    `FxConversion` the arithmetic multiplied by, never looked up a second time. A row
    whose price is in EUR and whose market value is in USD does not reconcile on its
    face, and these two are what make it legible.

    Both are `None` together, in three distinct situations that a reader must not
    have to tell apart from these fields alone: the position is already in the base
    currency (the identity -- no conversion happened), there was no rate so the row is
    unvalued anyway, or there is no price at all. The first is why the identity
    carries no date: a genuine published rate of exactly 1.0000 is still a rate, and
    `is_identity` is the question rather than `rate == 1`.
    """

    instrument_id: int
    symbol: str
    exchange: str
    currency: str
    quantity: Decimal
    avg_cost: Decimal
    cost_basis: Decimal
    realized_pnl: Decimal
    total_fees: Decimal
    first_acquired: date | None
    last_txn_date: date | None
    price: Decimal | None
    price_as_of: datetime | None
    price_source: str | None
    # Who wrote the price, as distinct from which tier it came out of. `price_source`
    # is the tier and answers "how immediate"; this answers "from where", and a
    # replayed fixture reaching the wire as `price_source: "live"` with nothing else
    # said is how an entire board came to show prices wrong by up to 43 percent while
    # looking exactly like a market.
    price_provider: str | None
    price_age_seconds: int | None
    freshness: str
    market_value: Decimal | None
    unrealized: Decimal | None
    unrealized_pct: Decimal | None
    weight: Decimal | None
    # This row's share of `total_cost`, which is a **different question** from `weight`:
    # the weight is a share of market value and needs a price, while this needs only the
    # ledger and an FX rate. `page-portfolio.md` puts the allocation block in v1 for that
    # reason -- "allocation by cost basis needs no market at all" -- and forbids switching
    # denominators silently, which is why this is its own field and not a mode of `weight`.
    #
    # Withheld for **every** row when `total_cost` is short by an amount nothing can state,
    # on the same all-or-nothing rule as `weight`: a share of a partial sum reads as a share
    # of the portfolio. It is exactly the condition that makes `coverage_by_cost` None.
    cost_share: Decimal | None
    unavailable_reason: str | None
    # Deliberately without defaults. Unit 12 added `price_age_seconds` and forgot it
    # in `_replace_weight`, which raised `TypeError` at the first call -- loudly, and
    # only because the field had no default. A default here would turn the same
    # omission into every weighted row silently reporting no conversion, which is a
    # wrong answer that looks like a base-currency holding.
    fx_rate: Decimal | None
    fx_rate_date: date | None

    @property
    def valued(self) -> bool:
        return self.market_value is not None


@dataclass(frozen=True, slots=True)
class ValuationResult:
    rows: tuple[PositionValuation, ...]
    base_currency: str
    total_value: Decimal | None
    total_cost: Decimal
    total_unrealized: Decimal | None
    total_realized: Decimal
    total_fees: Decimal
    coverage_by_cost: Decimal | None
    valued_count: int
    position_count: int
    excluded: tuple[int, ...]
    stale: tuple[str, ...]
    # Symbols priced from something other than a market. Collected here rather than
    # recomputed by `services/` so the list and the per-row `price_provider` cannot
    # disagree -- `data_quality.stale` had two producers that did disagree, which is
    # the defect Unit 7b-2 found by rendering a two-hour-old price.
    simulated: tuple[str, ...]
    as_of: datetime | None


def value_positions(
    positions: Mapping[int, Position],
    instruments: Mapping[int, InstrumentRef],
    prices: Mapping[int, PricePoint],
    fx: FxTable,
    base_currency: str,
    now: datetime,
    policy: StalePolicy,
) -> ValuationResult:
    """Value every position, in the user's base currency.

    `prices` may be missing keys and that is the normal case, not an error. An
    instrument missing from `instruments` is different: it means a position exists
    for something the instrument table does not describe, which is a referential
    problem in our own data rather than a market one, and the row is reported
    unvalued with a reason that says so instead of being dropped.
    """
    if now.tzinfo is None:
        raise ValueError(f"now must be tz-aware: {now!r}")

    rows: list[PositionValuation] = []
    # The converted cost of each row, positionally aligned with `rows`. Kept rather than
    # recomputed because it is the value `total_cost` was summed from: a share derived from
    # a second computation of the numerator could disagree with the denominator, which is
    # the shape this codebase has been bitten by five times.
    costs: list[Decimal | None] = []
    excluded: list[int] = []
    stale_symbols: list[str] = []
    simulated_symbols: list[str] = []
    contributing: list[datetime] = []

    total_cost = Decimal(0)
    cost_unstated = False
    total_realized = Decimal(0)
    total_fees = Decimal(0)
    valued_market = Decimal(0)
    valued_cost = Decimal(0)
    valued_unrealized = Decimal(0)

    for instrument_id in sorted(positions):
        position = positions[instrument_id]
        instrument = instruments.get(instrument_id)
        priced = _price_for(position, instrument, prices, fx, base_currency, now, policy)

        cost_in_base = _cost_in_base(position, instrument, fx, base_currency)
        if cost_in_base is not None:
            total_cost += cost_in_base
        elif position.cost_basis != 0:
            # A cost basis this function cannot convert is left out of `total_cost`,
            # so the denominator below is short by an amount nothing can state. Zero
            # is unconvertible in every currency and leaves the sum whole.
            cost_unstated = True
        # Realized P&L and fees are historical amounts in the instrument's
        # currency. Converting them properly needs the rate of each transaction's
        # own date, which is `get_period_pnl`'s problem and needs `fx_rate` rows
        # that do not exist. They are summed unconverted, which is exact while
        # every instrument shares the base currency and is the first thing to fix
        # when one does not -- so the mismatch is refused above rather than
        # quietly summed here.
        total_realized += position.realized_pnl
        total_fees += position.total_fees

        if priced.market_value is not None:
            valued_market += priced.market_value
            valued_cost += cost_in_base if cost_in_base is not None else Decimal(0)
            if priced.unrealized is not None:
                valued_unrealized += priced.unrealized
        elif position.quantity != 0:
            excluded.append(instrument_id)

        # `UNAVAILABLE` counts as stale here, and the reason is that this codebase
        # already has one definition of that word: `services/market.Quote.stale` is
        # `freshness in (STALE, UNAVAILABLE)`, and `get_quotes` fills the same
        # envelope field for every non-fresh price. Listing only `STALE` made a
        # portfolio holding a two-hour-old price report `stale: []` -- a field whose
        # whole job is to warn, saying nothing is wrong -- while a quote for the same
        # instrument listed it. Two producers of one field disagreeing about what it
        # means is the shape this project has been bitten by three times already.
        if priced.freshness in (staleness.STALE, staleness.UNAVAILABLE) and instrument:
            stale_symbols.append(instrument.symbol)
        # A price that exists but came from no market. Deliberately keyed off there
        # being a price at all: a holding nothing has ever quoted is `missing`, which
        # is a different statement from "we have a number and it is invented".
        if priced.price is not None and is_simulated(priced.price_provider) and instrument:
            simulated_symbols.append(instrument.symbol)
        if priced.price_as_of is not None and priced.market_value is not None:
            contributing.append(priced.price_as_of)

        rows.append(priced)
        costs.append(cost_in_base)

    complete = not excluded
    total_value = valued_market if complete else None
    total_unrealized = valued_unrealized if complete else None

    return ValuationResult(
        rows=tuple(_with_shares(rows, costs, total_value, total_cost, cost_unstated)),
        base_currency=base_currency,
        total_value=total_value,
        total_cost=total_cost,
        total_unrealized=total_unrealized,
        total_realized=total_realized,
        total_fees=total_fees,
        coverage_by_cost=_coverage_by_cost(valued_cost, total_cost, cost_unstated),
        valued_count=sum(1 for row in rows if row.valued),
        position_count=len(rows),
        excluded=tuple(excluded),
        stale=tuple(stale_symbols),
        simulated=tuple(simulated_symbols),
        as_of=min(contributing) if contributing else None,
    )


def _coverage_by_cost(
    valued_cost: Decimal, total_cost: Decimal, cost_unstated: bool
) -> Decimal | None:
    """What share of the portfolio's cost basis could be priced.

    Block 03 defines coverage as priced market value over *all* market value, and
    that formula cannot be evaluated: the market value of a position you could
    not price is precisely the unknown. Cost basis is the honest denominator --
    it is known for every position, it is in the same units as the numerator once
    converted, and it answers a question a reader actually has ("how much of what
    I put in is this figure covering").

    Named `coverage_by_cost` rather than `coverage` because `data_quality.coverage`
    is already a count string ("2/2") on every tool result and in the frontend,
    which parses it as a string on purpose. Two questions, two names: one of your
    two positions is unpriced, and it is 3% of your cost basis -- or 70% of it,
    which is a different afternoon.

    A portfolio with no cost basis at all -- everything closed, or nothing held --
    has nothing to weight and reads as complete. That mirrors the `"0/0"` decision
    on the count side, where an empty request is fully answered.

    `None` when a position's cost basis cannot be expressed in the base currency at
    all, because then the denominator is short by an unknown amount. Returning a
    ratio anyway is the failure this field exists to prevent: a EUR holding with no
    EUR/USD rate is unpriced *and* absent from `total_cost`, so the ratio came back
    as exactly 1 -- full coverage, quoted in a banner naming the position it does
    not cover.
    """
    if cost_unstated:
        return None
    if total_cost == 0:
        return Decimal(1)
    return _divide(valued_cost, total_cost)


def _with_shares(
    rows: list[PositionValuation],
    costs: list[Decimal | None],
    total_value: Decimal | None,
    total_cost: Decimal,
    cost_unstated: bool,
) -> list[PositionValuation]:
    """Attach both shares: of market value, and of cost basis.

    All or nothing for each, and the two conditions are **not the same one**. A weight
    needs a complete market value, so one unpriced holding withholds every weight -- see
    the module docstring: a weight computed against the priced subset reads as a weight
    against the portfolio. A cost share needs no market at all and is withheld only when
    `total_cost` itself is short, which is precisely when `coverage_by_cost` is None.

    That asymmetry is the point of having two fields. A portfolio with one unpriced holding
    has no weights and still has a complete allocation by cost, which is what makes
    `page-portfolio.md`'s "allocation still valid" row true.
    """
    # Every row is rebuilt when either share is available, where the weight pass this
    # replaced returned the list untouched. Equivalent because `_price_for` is the only
    # producer of these rows and it sets `weight=None` -- but it means this function
    # *assigns* both fields rather than filling in blanks, so a caller passing a row that
    # already carries a weight would have it recomputed. There is no such caller, and this
    # note is here so adding one is a decision rather than a surprise.
    weights_available = total_value is not None and total_value != 0
    shares_available = not cost_unstated and total_cost != 0
    if not weights_available and not shares_available:
        return rows
    out: list[PositionValuation] = []
    for row, cost in zip(rows, costs, strict=True):
        weight = (
            _divide(row.market_value, total_value)
            if weights_available and row.market_value is not None and total_value is not None
            else None
        )
        # A closed position is unconvertible in the same way an unpriced one is, and its
        # share is nonetheless statable: zero of anything is zero. This mirrors the loop
        # above, which leaves a zero cost basis out of `cost_unstated` for the same reason.
        stated = cost if cost is not None else (Decimal(0) if row.cost_basis == 0 else None)
        share = _divide(stated, total_cost) if shares_available and stated is not None else None
        out.append(_replace_shares(row, weight, share))
    return out


def _replace_shares(
    row: PositionValuation, weight: Decimal | None, cost_share: Decimal | None
) -> PositionValuation:
    # dataclasses.replace does not work on a frozen slots dataclass under every
    # supported Python without __getstate__ gymnastics, and spelling the fields
    # out here is checked by the type checker anyway.
    return PositionValuation(
        instrument_id=row.instrument_id,
        symbol=row.symbol,
        exchange=row.exchange,
        currency=row.currency,
        quantity=row.quantity,
        avg_cost=row.avg_cost,
        cost_basis=row.cost_basis,
        realized_pnl=row.realized_pnl,
        total_fees=row.total_fees,
        first_acquired=row.first_acquired,
        last_txn_date=row.last_txn_date,
        price=row.price,
        price_as_of=row.price_as_of,
        price_source=row.price_source,
        price_provider=row.price_provider,
        price_age_seconds=row.price_age_seconds,
        freshness=row.freshness,
        market_value=row.market_value,
        unrealized=row.unrealized,
        unrealized_pct=row.unrealized_pct,
        weight=weight,
        cost_share=cost_share,
        unavailable_reason=row.unavailable_reason,
        fx_rate=row.fx_rate,
        fx_rate_date=row.fx_rate_date,
    )


def _cost_in_base(
    position: Position,
    instrument: InstrumentRef | None,
    fx: FxTable,
    base_currency: str,
) -> Decimal | None:
    if instrument is None:
        return None
    conversion = fx.rate(instrument.currency, base_currency)
    if conversion is None:
        return None
    return position.cost_basis * conversion.rate


def _price_for(
    position: Position,
    instrument: InstrumentRef | None,
    prices: Mapping[int, PricePoint],
    fx: FxTable,
    base_currency: str,
    now: datetime,
    policy: StalePolicy,
) -> PositionValuation:
    """One row, valued or refused with a reason. Every branch names its cause."""
    symbol = instrument.symbol if instrument else f"instrument:{position.instrument_id}"
    exchange = instrument.exchange if instrument else ""
    currency = instrument.currency if instrument else ""
    base = dict(
        instrument_id=position.instrument_id,
        symbol=symbol,
        exchange=exchange,
        currency=currency,
        quantity=position.quantity,
        avg_cost=position.avg_cost,
        cost_basis=position.cost_basis,
        realized_pnl=position.realized_pnl,
        total_fees=position.total_fees,
        first_acquired=position.first_acquired,
        last_txn_date=position.last_txn_date,
        weight=None,
        cost_share=None,
    )

    def unvalued(
        reason: str,
        *,
        freshness: str,
        price: Decimal | None = None,
        price_as_of: datetime | None = None,
        price_source: str | None = None,
        price_provider: str | None = None,
        price_age_seconds: int | None = None,
    ) -> PositionValuation:
        # No conversion is reported for a row that was never converted. That covers
        # the no-rate refusal too: naming the rate we did not have would be a figure
        # attached to a value that does not exist.
        return PositionValuation(
            **base,
            price=price,
            price_as_of=price_as_of,
            price_source=price_source,
            price_provider=price_provider,
            price_age_seconds=price_age_seconds,
            freshness=freshness,
            market_value=None,
            unrealized=None,
            unrealized_pct=None,
            unavailable_reason=reason,
            fx_rate=None,
            fx_rate_date=None,
        )

    if instrument is None:
        return unvalued(
            f"instrument {position.instrument_id} has no row in the instrument table, "
            "so there is nothing to price it against",
            freshness=staleness.MISSING,
        )

    point = prices.get(position.instrument_id)
    if point is None:
        return unvalued(
            "no last price: the cache is cold and no minute bar has ever closed "
            f"for {symbol}",
            freshness=staleness.MISSING,
        )

    age_seconds = int((now - point.as_of).total_seconds())
    freshness = staleness.display_freshness(exchange, age_seconds, source=point.source)
    threshold = policy.threshold(exchange)
    age = staleness.age_phrase(point.source, point.as_of, age_seconds, exchange, threshold)

    # **The refusal reads the verdict rather than recomputing from seconds**, and
    # that is what makes the fourth pricing tier work at all. A settled close is
    # 24 hours old, so `age_seconds > policy.unavailable_after` would refuse every
    # one of them -- while `freshness` called it STALE. The row would carry a label
    # saying "shown, greyed" and no value, which is worse than the original
    # problem: a lying label rather than a missing number.
    verdict = policy.verdict(exchange, age_seconds, source=point.source)

    if verdict == staleness.UNAVAILABLE:
        too_old = staleness.too_old_phrase(
            point.source, point.as_of, age_seconds, policy.unavailable_after
        )
        return unvalued(
            f"the last price for {symbol} is {too_old}, so it is no longer presentable "
            "as current",
            freshness=staleness.UNAVAILABLE,
            price=point.price,
            price_as_of=point.as_of,
            price_source=point.source,
            price_provider=point.provider,
            price_age_seconds=age_seconds,
        )

    is_stale = verdict != staleness.FRESH
    if is_stale and policy.on_stale == "exclude":
        return unvalued(
            f"the last price for {symbol} is {age}, and this valuation excludes "
            "prices that are not current",
            freshness=staleness.STALE,
            price=point.price,
            price_as_of=point.as_of,
            price_source=point.source,
            price_provider=point.provider,
            price_age_seconds=age_seconds,
        )

    conversion = fx.rate(currency, base_currency)
    if conversion is None:
        return unvalued(
            f"{symbol} prices in {currency} and there is no {currency}/{base_currency} "
            "rate, so its value cannot be stated in the base currency",
            freshness=freshness,
            price=point.price,
            price_as_of=point.as_of,
            price_source=point.source,
            price_provider=point.provider,
            price_age_seconds=age_seconds,
        )

    market_value = position.quantity * point.price * conversion.rate
    cost_in_base = position.cost_basis * conversion.rate
    # Reported only when a conversion really happened. The identity is not a rate.
    fx_rate = None if conversion.is_identity else conversion.rate
    fx_rate_date = conversion.rate_date
    unrealized = market_value - cost_in_base
    return PositionValuation(
        **base,
        price=point.price,
        price_as_of=point.as_of,
        price_source=point.source,
        price_provider=point.provider,
        price_age_seconds=age_seconds,
        freshness=freshness,
        market_value=market_value,
        unrealized=unrealized,
        unrealized_pct=(_divide(unrealized, cost_in_base) if cost_in_base != 0 else None),
        unavailable_reason=age if is_stale else None,
        fx_rate=fx_rate,
        fx_rate_date=fx_rate_date,
    )
