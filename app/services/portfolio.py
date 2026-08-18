"""What the user holds, and what it is worth. All the I/O for `domain/ledger` and
`domain/valuation`, and the boundary conversion those two cannot do themselves.

Block 03's `services/portfolio.py` lists seven functions. One is here, because one
is all the data supports: `get_period_pnl`, `get_risk_metrics` and `get_bars` need
daily history and `daily_bar` has a single seeded row. Writing their signatures now
and raising `NotImplementedError` would put three names into the API surface that
the tool layer would then have to explain to a model, so they wait for the unit
that fetches bars.

## Why the conversion lives here and not in `domain/`

`domain` may not import `app.store`, so it cannot take a `store.Instrument` or a
psycopg row. It defines `Txn`, `InstrumentRef` and `PricePoint` and this module
builds them. That is four short mappings, and what it buys is that `fold_positions`
and `value_positions` are testable with literals -- no database, no fixtures, no
event loop -- which is why the ledger's property tests can run two hundred examples
in under a second.

## The DTO's row list is top-level for a structural reason

`Registry._drop_until_it_fits` enforces the 32KB tool-result cap by finding the
longest **top-level** list-valued key and binary-searching how many items fit. A
`positions` list nested inside a `portfolio` object would leave the cap with
nothing to trim: it would set `truncated: true` with `omitted_count: 0` and a note
asking the service to return less. That is a cap that does not cap, and the
failure it is supposed to prevent is a model inventing the rest of a clipped JSON
document.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TypedDict

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import ledger, valuation
from app.domain import series as series_domain
from app.domain.money import serialize
from app.domain.types import RAW, InstrumentRef
from app.services import ingest_poll, market
from app.services.market import DataQuality, DataQualityOut
from app.store import bars as bar_store
from app.store import fx as fx_store
from app.store import instruments as instrument_store
from app.store import ledger as ledger_store
from app.store import users as user_store

DEFAULT_BASE_CURRENCY = "USD"


# -- the wire shape -------------------------------------------------------------
#
# Declared here, beside the `as_json()` that produces it, for the reasons
# `services/chat.ChatAnswerOut` records: a `TypedDict` keeps every DTO in this layer
# a frozen dataclass, and it is what puts a real schema in `openapi.json` so
# `openapi-typescript` can type the board instead of handing it `unknown`.
#
# The declaration and the serializer can still drift, and the drift is quiet in the
# dangerous direction: FastAPI validates a response against the declared type and
# **drops** keys it does not know about. That is a boundary editing its own output,
# which this project forbids of `numeric_verify` and has no more business happening
# here. `tests/unit/test_portfolio_wire.py` therefore asserts key-set equality at
# both levels rather than that the response merely validates -- the row shape is
# nested, so a top-level check would leave nineteen fields unguarded.


class PositionRowOut(TypedDict):
    """One holding on the wire. Every number is a string; absence is null.

    Dates and timestamps are ISO strings. `freshness` is one of
    `domain/staleness.DISPLAY_FRESHNESS` and is what the page's three display tiers
    read; `unavailable_reason` is prose and is never parsed.
    """

    symbol: str
    exchange: str
    currency: str
    quantity: str
    avg_cost: str
    cost_basis: str
    realized_pnl: str
    total_fees: str
    first_acquired: str | None
    last_txn_date: str | None
    price: str | None
    price_as_of: str | None
    price_source: str | None
    # Who wrote the price, not which tier it came from. Null only when there is no
    # price. A value not in `domain/types.MARKET_SOURCES` means this figure did not
    # come from a market, and `data_quality.simulated` lists the symbols so a consumer
    # does not have to know that set.
    price_provider: str | None
    price_age_seconds: int | None
    freshness: str
    market_value: str | None
    unrealized: str | None
    unrealized_pct: str | None
    weight: str | None
    # Share of `total_cost`, not of market value -- the allocation block's denominator, and
    # deliberately a separate field rather than a mode of `weight`, because
    # `page-portfolio.md` forbids switching denominators without saying so. Null for every
    # row when `total_cost` is short by an amount nothing can state, which is the same
    # condition that makes `coverage_by_cost` null. A consumer must not divide `cost_basis`
    # by `total_cost` itself: those two are in different currencies on a foreign row.
    cost_share: str | None
    unavailable_reason: str | None
    # The conversion this row's figures were computed with, and the date it was
    # published for. Both null when the position is already in the base currency or
    # when nothing was converted. `fx_rate` is a string like every other number
    # here; `fx_rate_date` is a date, not a timestamp, because that is what a
    # published reference rate has.
    fx_rate: str | None
    fx_rate_date: str | None


class PnlPointOut(TypedDict):
    """One day of the series. Money is a string here like everywhere else."""

    day: str
    market_value: str
    cost_basis: str
    unrealized: str


class ContributionOut(TypedDict):
    """One holding's share of the window's change in unrealised P&L.

    `held_at_start` is on the wire because a bar for a position opened inside the window is
    its whole unrealised figure rather than a move, and a reader comparing two bars cannot
    tell those apart from the amount alone.
    """

    symbol: str
    exchange: str
    amount: str
    held_at_start: bool


class PnlOut(TypedDict):
    """The P&L series and its contributions, or a stated refusal.

    `available` false always carries `unavailable_reason`, and the two are separate fields
    because the reason is prose: a client must not parse it, and a client that had only the
    prose would have to. The reason a range can be unavailable is not an error -- `1H` needs
    minute bars, which cover only the instruments the streamer touches, and
    `page-portfolio.md` says a range covering part of the portfolio is a partial sum and is
    withheld rather than plotted.

    `withheld_days` counts the days inside the window that could not be stated at all. One
    at the start of a year is a history that begins late; two hundred is a feed that is not
    there, and the same field says both because the difference is the number.
    """

    range: str
    available: bool
    unavailable_reason: str | None
    base_currency: str
    start: str | None
    end: str | None
    withheld_days: int
    incomplete: list[str]
    points: list[PnlPointOut]
    contributions: list[ContributionOut]


class PortfolioOut(TypedDict):
    """A whole portfolio on the wire.

    Three of the totals are never null and three can be, and the split is not
    arbitrary: `total_cost`, `total_realized` and `total_fees` come out of the
    ledger and need no market, while `total_value` and `total_unrealized` need every
    position priced. `coverage_by_cost` is null when a holding's currency has no
    rate, because then `total_cost` is short by an amount nothing can state and the
    ratio would read as full coverage.

    There is deliberately **no partial sum** beside them. A field holding "the rows
    we could price add up to X" would be read as the portfolio's value by a person
    and, far worse, cited as one by a model -- this same object is a tool result, so
    a partial sum is a figure that would pass `numeric_verify` inside a false
    sentence. What a consumer gets instead is every row's own `market_value`, the
    count in `data_quality.coverage`, and `coverage_by_cost`; a caller that wants to
    own the partial sum has to do so explicitly.
    """

    as_of: str | None
    data_quality: DataQualityOut
    base_currency: str
    coverage_by_cost: str | None
    total_value: str | None
    total_cost: str
    total_unrealized: str | None
    total_realized: str
    total_fees: str
    positions: list[PositionRowOut]


def _maybe(value: Decimal | None) -> str | None:
    """Serialize, or keep absence absent.

    The whole DTO is `Decimal | None` fields and every one of them has to cross the
    JSON boundary as a string or a null. A `serialize(value or 0)` anywhere in here
    would turn "we could not compute this" into a confident zero, which is the
    single failure this service is built to avoid.
    """
    return None if value is None else serialize(value)


@dataclass(frozen=True, slots=True)
class PositionRow:
    """One holding on the wire. Every number is a string, absence is null."""

    symbol: str
    exchange: str
    currency: str
    quantity: str
    avg_cost: str
    cost_basis: str
    realized_pnl: str
    total_fees: str
    first_acquired: date | None
    last_txn_date: date | None
    price: str | None
    price_as_of: datetime | None
    price_source: str | None
    price_provider: str | None
    price_age_seconds: int | None
    freshness: str
    market_value: str | None
    unrealized: str | None
    unrealized_pct: str | None
    weight: str | None
    cost_share: str | None
    unavailable_reason: str | None
    fx_rate: str | None
    fx_rate_date: date | None

    def as_json(self) -> PositionRowOut:
        return {
            "symbol": self.symbol,
            "exchange": self.exchange,
            "currency": self.currency,
            "quantity": self.quantity,
            "avg_cost": self.avg_cost,
            "cost_basis": self.cost_basis,
            "realized_pnl": self.realized_pnl,
            "total_fees": self.total_fees,
            "first_acquired": self.first_acquired.isoformat() if self.first_acquired else None,
            "last_txn_date": self.last_txn_date.isoformat() if self.last_txn_date else None,
            "price": self.price,
            "price_as_of": self.price_as_of.isoformat() if self.price_as_of else None,
            "price_source": self.price_source,
            "price_provider": self.price_provider,
            "price_age_seconds": self.price_age_seconds,
            "freshness": self.freshness,
            "market_value": self.market_value,
            "unrealized": self.unrealized,
            "unrealized_pct": self.unrealized_pct,
            "weight": self.weight,
            "cost_share": self.cost_share,
            "unavailable_reason": self.unavailable_reason,
            "fx_rate": self.fx_rate,
            "fx_rate_date": self.fx_rate_date.isoformat() if self.fx_rate_date else None,
        }


@dataclass(frozen=True, slots=True)
class PortfolioResult:
    positions: tuple[PositionRow, ...]
    base_currency: str
    data_quality: DataQuality
    coverage_by_cost: str | None
    total_value: str | None
    total_cost: str
    total_unrealized: str | None
    total_realized: str
    total_fees: str
    as_of: datetime | None

    def as_json(self) -> PortfolioOut:
        return {
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "data_quality": self.data_quality.as_json(),
            "base_currency": self.base_currency,
            # Beside `data_quality.coverage`, not inside it. That field is a count
            # string ("2/2") which the frontend compares as a string on purpose, and
            # these two answer different questions: how many positions are unpriced,
            # and how much of the money they represent.
            "coverage_by_cost": self.coverage_by_cost,
            "total_value": self.total_value,
            "total_cost": self.total_cost,
            "total_unrealized": self.total_unrealized,
            "total_realized": self.total_realized,
            "total_fees": self.total_fees,
            # Top-level, so the 32KB cap has something to trim. See the module
            # docstring.
            "positions": [p.as_json() for p in self.positions],
        }


async def get_portfolio(
    conn: AsyncConnection,
    client: Redis,
    *,
    user_id: int,
    account_id: int | None = None,
    as_of: date | None = None,
    policy: valuation.StalePolicy | None = None,
    now: datetime | None = None,
) -> PortfolioResult:
    """Fold the ledger, price it, and report what could not be priced.

    `account_id` scopes the fold to one account; `None` is every account, which is the
    combined view and the default. The combined view **folds each account separately
    and sums**, which is not the same as folding every transaction together -- average
    cost belongs to the account holding the shares, so a sale realizes against that
    account's average and not against a blend with an untouched tranche somewhere else.
    `domain/ledger.merge_positions` documents the difference and a test asserts the two
    disagree, because "concatenate and fold once" is the implementation somebody will
    reach for and it reports a realized figure that happened in no account.

    `as_of` bounds the *ledger*, not the prices: it answers "what did I hold on
    that date", valued at the latest price available. Block 03's design has
    `as_of` also switching the price source to `daily_bar` for a historical date,
    and that half needs the bars this unit does not fetch -- so a past `as_of`
    gives a past holding at today's price, which is a real answer to a different
    question and is why the tool layer refuses the argument rather than accepting
    it and quietly meaning something else.

    Raises `ledger.UnfoldableTxnError` if the ledger contains a transaction with
    no folding rule. Deliberately not caught: a portfolio that silently omitted a
    `transfer_in` would be wrong in the user's favour or against it with no way to
    tell which, and the tool layer turns this into a message the model can relay.
    """
    moment = now or datetime.now(UTC)
    ledger_date = as_of or moment.date()
    policy = policy or valuation.StalePolicy.for_display()

    user = await user_store.fetch(conn, user_id=user_id)
    base_currency = user["base_currency"] if user else DEFAULT_BASE_CURRENCY

    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=ledger_date, account_id=account_id
    )
    positions = ledger.merge_positions(
        ledger.fold_positions(txns, ledger_date) for txns in by_account.values()
    )

    instrument_ids = sorted(positions)
    instruments = await instrument_store.by_ids(conn, instrument_ids)
    prices = await market.price_points(conn, client, instrument_ids, now=moment)
    rates = await fx_store.latest(conn)

    result = valuation.value_positions(
        positions,
        {i: _ref(row) for i, row in instruments.items()},
        prices,
        rates,
        base_currency,
        moment,
        policy,
    )
    return _as_dto(result)


def _ref(instrument: instrument_store.Instrument) -> InstrumentRef:
    """The boundary conversion, in one place and one direction."""
    return InstrumentRef(
        instrument_id=instrument.id,
        symbol=instrument.display_symbol,
        exchange=instrument.exchange,
        currency=instrument.currency,
    )


def _as_dto(result: valuation.ValuationResult) -> PortfolioResult:
    return PortfolioResult(
        positions=tuple(_row(row) for row in result.rows),
        base_currency=result.base_currency,
        data_quality=DataQuality(
            # `requested` is the position count rather than a caller's list: nobody
            # asked for a set of symbols here, so "how many of the things you asked
            # about could be answered" is "how many of your holdings could be
            # priced". `unresolved` stays empty for the same reason -- there is no
            # user-typed symbol that could have been misspelled.
            requested=result.position_count,
            answered=result.valued_count,
            stale=result.stale,
            # Passed through from the valuation rather than recomputed here.
            # `data_quality.stale` had two producers that disagreed -- a portfolio
            # holding a two-hour-old price reported `stale: []` while a quote for the
            # same instrument listed it -- and one producer is the fix that generalises.
            simulated=result.simulated,
        ),
        coverage_by_cost=_maybe(result.coverage_by_cost),
        total_value=_maybe(result.total_value),
        total_cost=serialize(result.total_cost),
        total_unrealized=_maybe(result.total_unrealized),
        total_realized=serialize(result.total_realized),
        total_fees=serialize(result.total_fees),
        as_of=result.as_of,
    )


def _row(row: valuation.PositionValuation) -> PositionRow:
    return PositionRow(
        symbol=row.symbol,
        exchange=row.exchange,
        currency=row.currency,
        quantity=serialize(row.quantity),
        avg_cost=serialize(row.avg_cost),
        cost_basis=serialize(row.cost_basis),
        realized_pnl=serialize(row.realized_pnl),
        total_fees=serialize(row.total_fees),
        first_acquired=row.first_acquired,
        last_txn_date=row.last_txn_date,
        price=_maybe(row.price),
        price_as_of=row.price_as_of,
        price_source=row.price_source,
        price_provider=row.price_provider,
        price_age_seconds=row.price_age_seconds,
        freshness=row.freshness,
        market_value=_maybe(row.market_value),
        unrealized=_maybe(row.unrealized),
        unrealized_pct=_maybe(row.unrealized_pct),
        weight=_maybe(row.weight),
        cost_share=_maybe(row.cost_share),
        unavailable_reason=row.unavailable_reason,
        fx_rate=_maybe(row.fx_rate),
        fx_rate_date=row.fx_rate_date,
    )


class AccountOut(TypedDict):
    """One account on the wire.

    Declared beside the serializer for the reason `PositionRowOut` records: FastAPI
    validates a response against the declared type and **drops** keys it does not know
    about, so a shape that lives only in a dict is a shape that can lose a field and
    keep returning 200.

    No holdings count and no value. Both would make this endpoint depend on pricing --
    a switcher that cannot render until every quote resolves is a switcher that breaks
    when a feed does, and the figures belong to the portfolio read that follows.
    """

    account_id: int
    name: str
    kind: str
    base_currency: str


async def get_accounts(conn: AsyncConnection, *, user_id: int) -> list[AccountOut]:
    """This user's active accounts, for the scope switcher to render.

    Its own read rather than a field on `PortfolioOut`, because the switcher has to be
    drawable before and independently of a portfolio -- including when the portfolio
    read is refusing with a 422 over an unfoldable transaction, which is exactly when
    somebody wants to change scope to find out which account it is in.
    """
    return [
        {
            "account_id": account.account_id,
            "name": account.name,
            "kind": account.kind,
            "base_currency": account.base_currency,
        }
        for account in await ledger_store.accounts_for(conn, user_id=user_id)
    ]


# -- the P&L series -------------------------------------------------------------
#
# `page-portfolio.md`'s two v2 chart blocks read one endpoint, because they are two
# renderings of one calculation: the baseline series is the window's shape and the
# contribution bars are its per-instrument decomposition. Two endpoints would be two
# folds of the same ledger over the same days, and the first thing a reader would ask is
# why the bars do not add up to the line.

# Which windows this can answer, and what each one means. A range is a product decision
# rather than arithmetic, which is why it lives here and not in `domain/series.py`.
#
# `1H` and `1D` are deliberately absent: they need `minute_bar`, which covers only the
# instruments the streamer is pointed at -- four of ten today. A range that covers part of
# the portfolio is a partial sum, and section 6 says a partial sum is withheld rather than
# plotted. `SegmentedControl` renders an unavailable segment as a live control that answers
# with the reason, which is what that primitive exists for.
INTRADAY_RANGES = ("1H", "1D")
DAILY_RANGE_DAYS = {"1W": 7, "1M": 30, "1Y": 365}
SINCE_HOLD = "since"
RANGES = (*INTRADAY_RANGES, *DAILY_RANGE_DAYS, SINCE_HOLD)
DEFAULT_RANGE = "1M"


@dataclass(frozen=True, slots=True)
class PnlPoint:
    day: date
    market_value: str
    cost_basis: str
    unrealized: str

    def as_json(self) -> PnlPointOut:
        return {
            "day": self.day.isoformat(),
            "market_value": self.market_value,
            "cost_basis": self.cost_basis,
            "unrealized": self.unrealized,
        }


@dataclass(frozen=True, slots=True)
class Contribution:
    symbol: str
    exchange: str
    amount: str
    held_at_start: bool

    def as_json(self) -> ContributionOut:
        return {
            "symbol": self.symbol,
            "exchange": self.exchange,
            "amount": self.amount,
            "held_at_start": self.held_at_start,
        }


@dataclass(frozen=True, slots=True)
class PnlResult:
    range: str
    available: bool
    unavailable_reason: str | None
    base_currency: str
    start: date | None
    end: date | None
    withheld_days: int
    incomplete: tuple[str, ...]
    points: tuple[PnlPoint, ...]
    contributions: tuple[Contribution, ...]

    def as_json(self) -> PnlOut:
        return {
            "range": self.range,
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "base_currency": self.base_currency,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "withheld_days": self.withheld_days,
            "incomplete": list(self.incomplete),
            "points": [p.as_json() for p in self.points],
            "contributions": [c.as_json() for c in self.contributions],
        }


def _unavailable(range_name: str, base_currency: str, reason: str) -> PnlResult:
    """A refusal that still names its range, so a client can render the control it pressed."""
    return PnlResult(
        range=range_name,
        available=False,
        unavailable_reason=reason,
        base_currency=base_currency,
        start=None,
        end=None,
        withheld_days=0,
        incomplete=(),
        points=(),
        contributions=(),
    )


async def get_period_pnl(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int | None = None,
    range_name: str = DEFAULT_RANGE,
    through: date | None = None,
) -> PnlResult:
    """Unrealised P&L per day over `range_name`, and each holding's contribution.

    **The window ends at the last settled session, not at now.** Every point is a close, so
    appending today's live price would put a different kind of figure at the end of the
    series -- and the two are not comparable: one is a settled consolidated close and the
    other is the last tick of a market still trading. The KPI row above the chart is where
    today's number belongs.

    `raw` closes, stated as a keyword because `adjust_kind` is in `daily_bar`'s primary key
    and because it has to match the ledger: the transactions record quantities and prices as
    traded, pre-split, with a split row doing the adjusting. A back-adjusted series against a
    raw-quantity fold applies the corporate action twice in opposite directions.

    The FX window reaches back beyond the series' start, because a rate published on the
    Friday before is what a Monday carries forward from -- and Frankfurter publishes
    business days only.
    """
    if range_name not in RANGES:
        return _unavailable(
            range_name,
            DEFAULT_BASE_CURRENCY,
            f"unknown range {range_name!r}; this endpoint answers {', '.join(RANGES)}",
        )

    user = await user_store.fetch(conn, user_id=user_id)
    base_currency = user["base_currency"] if user else DEFAULT_BASE_CURRENCY

    if range_name in INTRADAY_RANGES:
        return _unavailable(
            range_name,
            base_currency,
            f"{range_name} needs minute bars, which exist only for the instruments the "
            "streamer is pointed at. A range that covers part of the portfolio is a "
            "partial sum, so it is withheld rather than plotted",
        )

    end = through or ingest_poll.yesterday()
    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=end, account_id=account_id
    )
    first_trade = min(
        (txn.trade_date for txns in by_account.values() for txn in txns), default=None
    )
    if first_trade is None:
        return _unavailable(
            range_name,
            base_currency,
            "there are no transactions in this scope, so there is no period to compute over",
        )

    start = first_trade if range_name == SINCE_HOLD else end - timedelta(
        days=DAILY_RANGE_DAYS[range_name]
    )
    # A window whose start precedes the first trade has nothing to say before it, and a
    # series of zeros ahead of the first purchase reads as a portfolio that was flat rather
    # than absent. Clamping is not a silent narrowing: `start` is on the wire.
    start = max(start, first_trade)
    if start > end:
        return _unavailable(
            range_name,
            base_currency,
            f"the first transaction in this scope is {first_trade}, which is after the last "
            f"settled session ({end}); there is no window between them",
        )

    days = series_domain.calendar_days(start, end)
    held = sorted({txn.instrument_id for txns in by_account.values() for txn in txns})
    instruments = await instrument_store.by_ids(conn, held)
    refs = {i: _ref(row) for i, row in instruments.items()}

    # Reach back by the carry-forward window so the first day has something to carry from.
    lookback = start - timedelta(days=series_domain.CARRY_FORWARD_DAYS)
    closes = await bar_store.daily_closes(conn, held, lookback, end, adjust_kind=RAW)
    rates = await fx_store.rates_between(conn, lookback, end)

    result = series_domain.unrealized_series(
        by_account,
        refs,
        {i: dict(points) for i, points in closes.items()},
        {
            currency: by_day
            for (currency, quote), by_day in rates.items()
            if quote == base_currency
        },
        base_currency,
        days,
    )

    return PnlResult(
        range=range_name,
        available=True,
        unavailable_reason=None,
        base_currency=base_currency,
        start=start,
        end=end,
        withheld_days=len(result.withheld_days),
        incomplete=result.incomplete,
        points=tuple(
            PnlPoint(
                day=point.day,
                market_value=serialize(point.market_value),
                cost_basis=serialize(point.cost_basis),
                unrealized=serialize(point.unrealized),
            )
            for point in result.points
        ),
        contributions=tuple(
            Contribution(
                symbol=item.symbol,
                exchange=refs[item.instrument_id].exchange,
                amount=serialize(item.amount),
                held_at_start=item.held_at_start,
            )
            for item in result.contributions
        ),
    )
