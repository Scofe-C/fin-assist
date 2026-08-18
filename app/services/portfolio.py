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
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TypedDict

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import ledger, valuation
from app.domain.money import serialize
from app.domain.types import InstrumentRef
from app.services import market
from app.services.market import DataQuality, DataQualityOut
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
    freshness: str
    market_value: str | None
    unrealized: str | None
    unrealized_pct: str | None
    weight: str | None
    unavailable_reason: str | None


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
    freshness: str
    market_value: str | None
    unrealized: str | None
    unrealized_pct: str | None
    weight: str | None
    unavailable_reason: str | None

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
            "freshness": self.freshness,
            "market_value": self.market_value,
            "unrealized": self.unrealized,
            "unrealized_pct": self.unrealized_pct,
            "weight": self.weight,
            "unavailable_reason": self.unavailable_reason,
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
    as_of: date | None = None,
    policy: valuation.StalePolicy | None = None,
    now: datetime | None = None,
) -> PortfolioResult:
    """Fold the ledger, price it, and report what could not be priced.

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

    txns = await ledger_store.txns_for(conn, user_id=user_id, as_of=ledger_date)
    positions = ledger.fold_positions(txns, ledger_date)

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
        freshness=row.freshness,
        market_value=_maybe(row.market_value),
        unrealized=_maybe(row.unrealized),
        unrealized_pct=_maybe(row.unrealized_pct),
        weight=_maybe(row.weight),
        unavailable_reason=row.unavailable_reason,
    )
