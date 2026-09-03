"""What the user holds, and what it is worth. All the I/O for `domain/ledger` and
`domain/valuation`, and the boundary conversion those two cannot do themselves.

Five of Block 03's seven functions. Signatures are deliberately **not** written ahead
of the data to raise `NotImplementedError`, because that puts names into the API
surface the tool layer then has to explain to a model -- which is why `get_bars` is
absent rather than stubbed: no page and no tool asks for a raw bar series.

The conversion lives here because `domain` may not import `app.store`, so it cannot
take a `store.Instrument` or a psycopg row. It defines `Txn`, `InstrumentRef` and
`PricePoint` and this module builds them, which is what keeps `fold_positions` and
`value_positions` testable with literals -- no database, no fixtures, no event loop.

**The DTO's row list is top-level for a structural reason.**
`Registry._drop_until_it_fits` enforces the 32KB tool-result cap by finding the
longest **top-level** list-valued key. A `positions` list nested inside a `portfolio`
object leaves the cap nothing to trim: `truncated: true` with `omitted_count: 0`, a
cap that does not cap, against the failure of a model inventing the rest of a clipped
JSON document.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import TypedDict

from psycopg import AsyncConnection
from redis.asyncio import Redis

from app.domain import ledger, risk_model, valuation
from app.domain import series as series_domain
from app.domain.money import serialize
from app.domain.types import BACK, RAW, InstrumentRef, Txn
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
# Declared beside the `as_json()` that produces it, so every DTO here stays a frozen
# dataclass and `openapi.json` still gets a real schema for `openapi-typescript`.
#
# The two can drift, quietly and in the dangerous direction: FastAPI validates a
# response against the declared type and **drops** keys it does not know about -- a
# boundary editing its own output. `tests/unit/test_portfolio_wire.py` asserts key-set
# equality at **both** levels, because the row shape is nested and a top-level check
# would leave nineteen fields unguarded.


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
    """One point of the series. Money is a string here like everywhere else.

    `day` is always the session the point belongs to. `at` is the **instant**, and is
    populated only at minute resolution -- a daily point has no instant, because the
    provider gives a session start and no close time and a fabricated 20:00Z would be our
    clock wearing the provider's. Two fields rather than one that changes meaning: a name
    holding sometimes-a-date-and-sometimes-an-instant forces a branch at every read site
    forever, and the nullability here is the honest half of the same distinction.
    """

    day: str
    at: str | None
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

    `available` false always carries `unavailable_kind`, a token from
    `UNAVAILABLE_KINDS`, and `unavailable_reason`, which is prose a client must not
    parse. An unavailable range is not an error: a window covering part of the portfolio
    would be a partial sum and is withheld rather than plotted.

    `withheld_days` counts the days inside the window that could not be stated at all.
    One at the start of a year is a history that begins late and two hundred is a feed
    that is not there; the same field says both, because the difference is the number.

    `symbol` is the **scope**, echoed back as stored so a control can mark the segment in
    force, and `null` is the whole portfolio. It is what every figure here is *about*,
    which is why an unknown one refuses rather than falling back as an unknown `range`
    does.
    """

    range: str
    symbol: str | None
    resolution: str
    available: bool
    unavailable_kind: str | None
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

    `total_cost`, `total_realized` and `total_fees` come out of the ledger and need no
    market, so they are never null. `total_value` and `total_unrealized` need every
    position priced. `coverage_by_cost` is null when a holding's currency has no rate,
    because `total_cost` is then short by an amount nothing can state and the ratio would
    read as full coverage.

    There is deliberately **no partial sum**. A field holding "the rows we could price
    add up to X" reads as the portfolio's value to a person and would be cited as one by
    a model, since this object is also a tool result. A consumer gets every row's own
    `market_value`, the count in `data_quality.coverage`, and `coverage_by_cost`; owning
    a partial sum has to be explicit.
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

    `account_id` scopes the fold to one account and `None` is the combined view, which
    **folds each account separately and sums**. Not the same as folding every
    transaction together: average cost belongs to the account holding the shares, so a
    sale realizes against that account's average rather than a blend with an untouched
    tranche elsewhere. `domain/ledger.merge_positions` carries the argument and a test
    asserts the two disagree, because concatenate-and-fold-once is what somebody will
    reach for and it reports a realized figure that happened in no account.

    `as_of` bounds the *ledger*, not the prices: it answers what was held on that date,
    valued at the latest price available. Switching the price source to `daily_bar` for a
    historical date is the unbuilt half, which is why the tool layer refuses the argument
    rather than quietly meaning something else.

    Raises `ledger.UnfoldableTxnError` on a transaction with no folding rule, and
    deliberately does not catch it: a portfolio silently omitting a `transfer_in` is
    wrong in one direction or the other with no way to tell which.
    """
    result, _ = await _value_whole_portfolio(
        conn,
        client,
        user_id=user_id,
        account_id=account_id,
        as_of=as_of,
        policy=policy,
        now=now,
    )
    return _as_dto(result)


async def _value_whole_portfolio(
    conn: AsyncConnection,
    client: Redis,
    *,
    user_id: int,
    account_id: int | None,
    as_of: date | None,
    policy: valuation.StalePolicy | None,
    now: datetime | None,
) -> tuple[valuation.ValuationResult, dict[int, instrument_store.Instrument]]:
    """Fold and value the whole scope, and hand back the instruments as well.

    Extracted so `get_holding` can reach the **same** valuation rather than running a
    one-row one, which is not a tidying-up: `weight` and `cost_share` have portfolio-wide
    denominators, so a detail page valuing one position on its own would show a share of
    itself -- 100%, every time -- beside a list page showing the true 12%. Two figures from
    two computations, disagreeing, which is the failure the whole three-consumers layering
    exists to make structurally impossible. Unit 21 made the same argument for the per-symbol
    P&L series and asserted the parts sum to the whole; the equivalent here is that the
    detail row **is** the list row, so there is nothing to reconcile.

    The instruments come back beside the result because `InstrumentRef` deliberately carries
    only the four fields valuation needs -- no `name`, no `asset_class` -- and the detail
    page's header wants both. Returning the map is cheaper than a second `by_ids` round trip
    over one id, and it cannot disagree with the one the valuation was built from.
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
    return result, instruments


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
# `1D` is answered from `minute_bar` as of Unit 22 and `1H` still is not, which is the
# asymmetry Unit 21 put on the wire: one needed data and the other needs a market trading
# in the hour asked about. `INTRADAY_RANGES` is what still refuses outright.
SESSION_RANGE = "1D"
INTRADAY_RANGES = ("1H",)
DAILY_RANGE_DAYS = {"1W": 7, "1M": 30, "1Y": 365}
SINCE_HOLD = "since"
RANGES = (*INTRADAY_RANGES, SESSION_RANGE, *DAILY_RANGE_DAYS, SINCE_HOLD)

# What the points in an answer are. A client switches on this rather than on the range
# name: `at` is populated for one of them and null for the other, and a renderer that
# inferred the resolution from `range == "1D"` would be re-deriving a backend decision --
# the mistake Unit 21 removed from the copy path.
DAILY_RESOLUTION = "daily"
MINUTE_RESOLUTION = "minute"
RESOLUTIONS = (DAILY_RESOLUTION, MINUTE_RESOLUTION)

# How many covered sessions back to look for one that can actually be stated. A session
# holding a transaction is unstatable -- `txn` has no time of day -- so `1D` walks back to
# the newest session that is both covered and statable rather than refusing outright. The
# bound is what keeps that a lookup and not a scan of the whole history.
SESSION_LOOKBACK = 10
DEFAULT_RANGE = "1M"

# Why a window could not be answered, as a closed set. `unavailable_reason` stays the
# prose diagnostic a client must never parse; this is the token it keys its copy off.
#
# **The two intraday members are deliberately not one.** `1D` is a *data* refusal --
# measured, Alpaca serves 1-minute bars on the consolidated tape for any window ending
# before today, so those bars are collectable and this is not-collected-yet. `1H` is a
# *design* refusal that survives any backfill: an hour only means anything for a market
# trading in it, and for a US equity the trailing hour is the window `feed=sip` refuses
# and this project will not answer from IEX instead. One sentence for both collapses
# not-collected-yet into cannot-be-collected.
#
# The two members about a *subject* are named separately below, because a second endpoint
# refuses for the same two reasons and two spellings of one concept is the shape this
# module has already been bitten by. See `dependencies.md`, "A range, a scope, or any
# other reason a window is withheld".
SCOPE_UNAVAILABLE_KINDS = (
    # An instrument this deployment has never had. A data defect or a typo.
    "unknown_symbol",
    # An instrument that exists and has no transactions under the scope asked about. Kept
    # apart from the above because telling somebody who has narrowed to Retirement that
    # their MSFT does not exist sends them to hunt a defect instead of to the switcher.
    "not_held_in_scope",
)

UNAVAILABLE_KINDS = (
    "unknown_range",
    "intraday_hour",
    "intraday_session",
    "session_unstatable",
    *SCOPE_UNAVAILABLE_KINDS,
    "no_transactions",
    "window_before_first_trade",
)


@dataclass(frozen=True, slots=True)
class PnlPoint:
    day: date
    market_value: str
    cost_basis: str
    unrealized: str
    at: datetime | None = None

    def as_json(self) -> PnlPointOut:
        return {
            "day": self.day.isoformat(),
            "at": self.at.isoformat() if self.at else None,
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
    symbol: str | None
    resolution: str
    available: bool
    unavailable_kind: str | None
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
            "symbol": self.symbol,
            "resolution": self.resolution,
            "available": self.available,
            "unavailable_kind": self.unavailable_kind,
            "unavailable_reason": self.unavailable_reason,
            "base_currency": self.base_currency,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "withheld_days": self.withheld_days,
            "incomplete": list(self.incomplete),
            "points": [p.as_json() for p in self.points],
            "contributions": [c.as_json() for c in self.contributions],
        }


def _unavailable(
    range_name: str,
    base_currency: str,
    kind: str,
    reason: str,
    symbol: str | None = None,
) -> PnlResult:
    """A refusal that still names its range and its scope, so a client can render both.

    `kind` is checked against the closed set here rather than trusted, because the whole
    value of a token over prose is that a client can exhaustively switch on it -- and a
    member that exists only at one call site is a member no catalogue has a message for.
    """
    if kind not in UNAVAILABLE_KINDS:  # pragma: no cover - a programming error
        raise ValueError(f"unknown unavailable kind {kind!r}")
    return PnlResult(
        range=range_name,
        symbol=symbol,
        # A refusal still declares one, because a client picks its renderer from this
        # before it knows whether there are points. The range decides it, since that is
        # all a refused answer knows.
        resolution=MINUTE_RESOLUTION if range_name == SESSION_RANGE else DAILY_RESOLUTION,
        available=False,
        unavailable_kind=kind,
        unavailable_reason=reason,
        base_currency=base_currency,
        start=None,
        end=None,
        withheld_days=0,
        incomplete=(),
        points=(),
        contributions=(),
    )


async def _session_pnl(
    conn: AsyncConnection,
    *,
    by_account: Mapping[object, Sequence[Txn]],
    base_currency: str,
    scope_symbol: str | None,
    through: date,
) -> PnlResult:
    """`1D`: one UTC day of minutes, for the newest session that can actually be drawn.

    **Which session is a data question, not a calendar one**: the newest day on which
    *every* held instrument has minute bars. A day the calendar calls a session but
    nothing collected is not a day this can draw, and it cannot be "yesterday" either --
    measured, the consolidated tape refuses a window ending yesterday once the day has
    rolled over in UTC.

    **It walks back past a session it cannot state.** `txn` carries a trade date and no
    time, so a session containing a transaction has an unknowable quantity at minute
    granularity and `domain.intraday_series` raises rather than guessing. The session
    drawn goes on the wire, so nothing is silent about which day it is.

    The FX rate is the session's, one per currency, because `fx_rate` publishes daily: a
    foreign holding's intraday line moves with its price and the currency is held flat.
    """
    held_ids = sorted({txn.instrument_id for txns in by_account.values() for txn in txns})
    coverage = await bar_store.minute_bar_days(conn, held_ids)
    instruments = await instrument_store.by_ids(conn, held_ids)
    refs = {i: _ref(row) for i, row in instruments.items()}

    # Only instruments actually *held* on a candidate day need a bar. A position sold to zero
    # years ago must not veto every session, which is the same rule
    # `domain/series._value` applies per day: zero quantity needs no price.
    def gaps(session: date) -> set[str] | None:
        """Which held instruments have no minute bars on `session`.

        `None` means the day is **not a candidate at all**, because nothing was held on
        it -- a third answer rather than an empty set. A day before the first purchase
        has no holdings, so every holding trivially has a bar, so an empty set said
        "fully covered" and drew 1,440 points of zero for a portfolio that did not exist.

        Only instruments actually held count: a position sold to zero must not veto every
        session for want of a minute bar.
        """
        positions = series_domain.positions_on(by_account, session)
        wanted = {i for i, p in positions.items() if p.quantity != 0}
        if not wanted:
            return None
        have = coverage.get(session, set())
        return {
            refs[i].symbol if i in refs else f"instrument:{i}" for i in sorted(wanted - have)
        }

    candidates = [through - timedelta(days=back) for back in range(SESSION_LOOKBACK + 1)]
    covered = [day for day in candidates if gaps(day) == set()]
    if not covered:
        # Name the newest candidate's gap rather than every candidate's: a list of ten days'
        # missing symbols is noise, and the newest is the one a reader is asking about.
        newest = gaps(through)
        detail = (
            f"nothing was held on {through}"
            if newest is None
            else f"on {through} these have no minute bars: {', '.join(sorted(newest))}"
        )
        return _unavailable(
            SESSION_RANGE,
            base_currency,
            "intraday_session",
            f"1D needs minute bars for every holding across one UTC day. In the "
            f"{SESSION_LOOKBACK + 1} days to {through} no such day is stored -- {detail}. "
            "They are obtainable; see scripts/backfill_minute_bars.py",
            symbol=scope_symbol,
        )

    session = None
    blocked: list[date] = []
    for day in covered:
        if any(txn.trade_date == day for txns in by_account.values() for txn in txns):
            blocked.append(day)
            continue
        session = day
        break

    if session is None:
        return _unavailable(
            SESSION_RANGE,
            base_currency,
            "session_unstatable",
            f"every stored session in this scope holds a transaction "
            f"({', '.join(d.isoformat() for d in blocked)}), and txn carries no time of day, "
            "so the quantity held during the session cannot be stated",
            symbol=scope_symbol,
        )

    day_start = datetime(session.year, session.month, session.day, tzinfo=UTC)
    minutes = await bar_store.minute_closes(
        conn, held_ids, day_start, day_start + timedelta(days=1)
    )

    # Strictly *before* the session. The session's own daily close would value the minutes
    # before an exchange opened at the price it ended the day at -- a figure from the future
    # of the point being drawn.
    prior_from = session - timedelta(days=series_domain.CARRY_FORWARD_DAYS)
    prior = await bar_store.daily_closes(
        conn, held_ids, prior_from, session - timedelta(days=1), adjust_kind=RAW
    )
    prior_closes = {i: points[-1][1] for i, points in prior.items() if points}

    rate_rows = await fx_store.rates_between(conn, prior_from, session)
    rates: dict[str, Decimal] = {}
    for (currency, quote), by_day in rate_rows.items():
        if quote != base_currency:
            continue
        published = [(day, rate) for day, rate in by_day.items() if day <= session]
        if published:
            rates[currency] = max(published)[1]

    try:
        result = series_domain.intraday_series(
            by_account,
            refs,
            {i: dict(points) for i, points in minutes.items()},
            prior_closes,
            rates,
            base_currency,
            session,
        )
    except series_domain.IntradaySessionUnstatable as exc:
        # Unreachable through the walk above, which already skipped these. Kept because the
        # domain owns the rule and a second caller must not have to know that the check was
        # duplicated out here -- and because a silent disagreement between the two would be
        # the shape this codebase keeps paying for.
        return _unavailable(
            SESSION_RANGE, base_currency, "session_unstatable", str(exc), symbol=scope_symbol
        )

    if not result.points:
        return _unavailable(
            SESSION_RANGE,
            base_currency,
            "intraday_session",
            f"no minute of {session} could be stated; missing: "
            f"{', '.join(result.incomplete) or 'unknown'}",
            symbol=scope_symbol,
        )

    return PnlResult(
        range=SESSION_RANGE,
        symbol=scope_symbol,
        resolution=MINUTE_RESOLUTION,
        available=True,
        unavailable_kind=None,
        unavailable_reason=None,
        base_currency=base_currency,
        # One session, so the window's ends are the same date. A client reading `start` and
        # `end` to label the window gets the day, and `points[].at` carries the minutes.
        start=session,
        end=session,
        withheld_days=result.withheld_minutes,
        incomplete=result.incomplete,
        points=tuple(
            PnlPoint(
                day=session,
                at=point.at,
                market_value=serialize(point.market_value),
                cost_basis=serialize(point.cost_basis),
                unrealized=serialize(point.unrealized),
            )
            for point in result.points
        ),
        # A single session decomposed by holding is a legitimate question and it is not this
        # one: `Contribution` measures the change between the window's first and last stated
        # points, and over one session that is the day's move rather than the period's. Left
        # empty rather than filled with a figure the block above it does not describe.
        contributions=(),
    )


async def get_period_pnl(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int | None = None,
    range_name: str = DEFAULT_RANGE,
    symbol: str | None = None,
    through: date | None = None,
) -> PnlResult:
    """Unrealised P&L per day over `range_name`, and each holding's contribution.

    `symbol` narrows the series to one instrument. The arithmetic is unchanged --
    `domain/series.py` is handed a smaller ledger and knows nothing about the scope -- which
    is the point: a per-instrument series computed by a second function could disagree with
    the portfolio series it is supposed to be a part of.

    **An unknown scope refuses; an unknown range falls back.** They are not the same
    tolerance and the asymmetry is deliberate. A range is a view preference, so a
    hand-edited URL is not worth a page. A scope is what every figure in the answer is
    *about*, and quietly widening `symbol=NVDA` to the whole portfolio would relabel a
    number rather than lose a preference -- the rule `board.scopeHref` already follows for
    `account`. The two scope refusals are also kept apart from each other: an instrument
    this deployment never had is `unknown_symbol`, while one held in a different account is
    `not_held_in_scope`, and collapsing them would tell a reader who had narrowed to one
    account that their holding does not exist.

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
            "unknown_range",
            f"unknown range {range_name!r}; this endpoint answers {', '.join(RANGES)}",
        )

    user = await user_store.fetch(conn, user_id=user_id)
    base_currency = user["base_currency"] if user else DEFAULT_BASE_CURRENCY

    # Resolve the scope before judging the range, so `?symbol=NOPE&range=1H` reports the
    # symbol. Of the two problems that request has, one is the client's to fix and the
    # other is this deployment's, and naming the fixable one is more use.
    scope_symbol: str | None = None
    scope_id: int | None = None
    if symbol is not None:
        match = (await instrument_store.resolve_symbols(conn, [symbol])).get(symbol)
        if match is None:
            return _unavailable(
                range_name,
                base_currency,
                "unknown_symbol",
                f"no active instrument is called {symbol!r}",
                symbol=symbol,
            )
        scope_symbol, scope_id = match.display_symbol, match.id

    if range_name in INTRADAY_RANGES:
        return _unavailable(
            range_name,
            base_currency,
            "intraday_hour",
            "1H needs a market trading in the hour asked about. A portfolio holding both "
            "a crypto pair and a US equity meets an open exchange and a shut one in the "
            "same hour, so the sum would be one holding moving while the rest sit frozen "
            "-- and for a US equity the trailing hour is the window the consolidated tape "
            "refuses, which this deployment will not answer from a single venue instead. "
            "Unlike 1D this is not a collection problem and no backfill lifts it",
            symbol=scope_symbol,
        )

    end = through or ingest_poll.settled_utc_day()
    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=end, account_id=account_id
    )
    if scope_id is not None:
        # Filter rather than query narrowly, so the fold that runs is the same fold the
        # portfolio series runs -- including `merge_positions` over however many accounts
        # hold it, which is where Unit 13's split defect lives.
        by_account = {
            account: kept
            for account, txns in by_account.items()
            if (kept := [txn for txn in txns if txn.instrument_id == scope_id])
        }
        if not by_account:
            return _unavailable(
                range_name,
                base_currency,
                "not_held_in_scope",
                f"{scope_symbol} exists but is not held in this scope; it may be held in "
                "another account",
                symbol=scope_symbol,
            )

    first_trade = min(
        (txn.trade_date for txns in by_account.values() for txn in txns), default=None
    )
    if first_trade is None:
        return _unavailable(
            range_name,
            base_currency,
            "no_transactions",
            "there are no transactions in this scope, so there is no period to compute over",
            symbol=scope_symbol,
        )

    if range_name == SESSION_RANGE:
        return await _session_pnl(
            conn,
            by_account=by_account,
            base_currency=base_currency,
            scope_symbol=scope_symbol,
            through=end,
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
            "window_before_first_trade",
            f"the first transaction in this scope is {first_trade}, which is after the last "
            f"settled session ({end}); there is no window between them",
            symbol=scope_symbol,
        )

    return await _window_series(
        conn,
        label=range_name,
        by_account=by_account,
        base_currency=base_currency,
        scope_symbol=scope_symbol,
        start=start,
        end=end,
    )


async def get_window_pnl(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int | None = None,
    start: date,
    end: date,
    symbol: str | None = None,
    label: str | None = None,
) -> PnlResult:
    """The same series over an arbitrary `[start, end]` rather than a named range.

    A report period is not one of the six windows a chart offers -- July is July, not
    "the last 31 days" -- so a report reads through here.

    **It does not clamp to the first transaction, and that is the whole difference.**
    `get_period_pnl` moves `start` forward because leading zeros read as a portfolio that
    was flat rather than absent, which is a *chart* decision. Clamping in a report would
    put the opening purchase's flow on the opening day, where the return chain treats it
    as capital that was already there; `facts.period.partial` is what tells a reader what
    the leading zeros mean.

    One implementation, two entry points, because a second series function would be free
    to disagree with the chart.
    """
    if end < start:
        raise ValueError(f"a window ends after it starts: {start} .. {end}")

    user = await user_store.fetch(conn, user_id=user_id)
    base_currency = user["base_currency"] if user else DEFAULT_BASE_CURRENCY
    window = label or f"{start.isoformat()}..{end.isoformat()}"

    scope_symbol: str | None = None
    scope_id: int | None = None
    if symbol is not None:
        match = (await instrument_store.resolve_symbols(conn, [symbol])).get(symbol)
        if match is None:
            return _unavailable(
                window,
                base_currency,
                "unknown_symbol",
                f"no active instrument is called {symbol!r}",
                symbol=symbol,
            )
        scope_symbol, scope_id = match.display_symbol, match.id

    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=end, account_id=account_id
    )
    if scope_id is not None:
        by_account = {
            account: kept
            for account, txns in by_account.items()
            if (kept := [txn for txn in txns if txn.instrument_id == scope_id])
        }
        if not by_account:
            return _unavailable(
                window,
                base_currency,
                "not_held_in_scope",
                f"{scope_symbol} exists but is not held in this scope; it may be held in "
                "another account",
                symbol=scope_symbol,
            )

    if not any(by_account.values()):
        return _unavailable(
            window,
            base_currency,
            "no_transactions",
            "there are no transactions in this scope, so there is no period to compute over",
            symbol=scope_symbol,
        )

    return await _window_series(
        conn,
        label=window,
        by_account=by_account,
        base_currency=base_currency,
        scope_symbol=scope_symbol,
        start=start,
        end=end,
    )


async def _window_series(
    conn: AsyncConnection,
    *,
    label: str,
    by_account: Mapping[object, Sequence[Txn]],
    base_currency: str,
    scope_symbol: str | None,
    start: date,
    end: date,
) -> PnlResult:
    """The arithmetic half, shared by the named-range and arbitrary-window entries.

    Everything above it is scope resolution and range policy, which differ; from
    here down the two callers are the same computation and must stay so.
    """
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
        range=label,
        symbol=scope_symbol,
        resolution=DAILY_RESOLUTION,
        available=True,
        unavailable_kind=None,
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


# -- one holding, and its ledger ------------------------------------------------
#
# `page-holding-detail.md` reads two endpoints and not one, and the split is required by
# its own acceptance criterion 2: a `transfer_in` row must be visible on the transaction
# table **while the figures above it are replaced by the fold failure**. One read serving
# both would answer 422 for the whole page, taking the explanation down with the symptom --
# which that spec names as the worst available outcome, since this table is what the
# fold-failure state everywhere else refers to.
#
# So `get_holding` folds and can refuse; `get_holding_txns` never folds and cannot.


class HoldingOut(TypedDict):
    """One holding's facts, or a stated refusal about the subject.

    `position` is `PositionRowOut`, **the same shape `/v1/positions` serves** rather than
    a detail-page variant: the row is picked out of the whole-portfolio valuation, so
    `weight` and `cost_share` carry their portfolio-wide denominators and every figure
    here is the object the list already rendered. A per-holding valuation would make
    those two shares 100% by construction while the list showed 12%.

    `available` false always carries an `unavailable_kind` from
    `SCOPE_UNAVAILABLE_KINDS` and a `position` of null. It is a **200 and not a 404**, so
    a client chooses its not-found state from a token rather than by reading prose.

    `name` and `asset_class` come from `instrument` and survive a refusal of kind
    `not_held_in_scope`: the instrument is real, and naming it is what lets a page say
    "AAPL is not held in this account" rather than "not found".

    `instrument_active` is a **label, not a refusal**, and that is the decision it
    records. A deactivated instrument stops being fetched; it does not stop being held,
    and every figure on this page still folds out of a ledger that has not changed. So
    the page renders normally and says the instrument is switched off, rather than
    refusing -- which would hide a position, and would make the `/holdings` row linking
    here a link to a page denying the thing it came from exists. `null` when there is no
    instrument to say it about, which is the `unknown_symbol` refusal and nothing else.
    """

    symbol: str | None
    name: str | None
    exchange: str | None
    asset_class: str | None
    instrument_active: bool | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    as_of: str | None
    base_currency: str
    data_quality: DataQualityOut
    position: PositionRowOut | None


@dataclass(frozen=True, slots=True)
class HoldingResult:
    symbol: str | None
    name: str | None
    exchange: str | None
    asset_class: str | None
    instrument_active: bool | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    as_of: datetime | None
    base_currency: str
    data_quality: DataQuality
    position: PositionRow | None

    def as_json(self) -> HoldingOut:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "exchange": self.exchange,
            "asset_class": self.asset_class,
            "instrument_active": self.instrument_active,
            "available": self.available,
            "unavailable_kind": self.unavailable_kind,
            "unavailable_reason": self.unavailable_reason,
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "base_currency": self.base_currency,
            "data_quality": self.data_quality.as_json(),
            "position": self.position.as_json() if self.position else None,
        }


class TxnRowOut(TypedDict):
    """One ledger row on the wire. Money is a string; absence is null.

    `fold_effect` is a member of `domain/ledger.FOLD_EFFECTS` and `stops_the_fold` is
    derived from it there. Both travel rather than being derived by a client, because the
    effect is **not a property of the row**: whether a `buy` was applied depends on
    whether a later row corrects it, so deriving it from `kind` and `reverses_txn_id`
    computes the answer from the wrong two fields.

    An effect **and** a boolean, rather than one of them. Two effects stop the fold and
    need two sentences -- a kind nobody has written a rule for, and a correction whose
    target is not in this ledger -- while `reduces_without_realizing` is a successful fold
    whose content is that a column did not move. So the boolean cannot be inferred from
    an effect reading like bad news. A matched correction stops nothing: it and the row
    it names are gone from the figures, which is what `reversal` and `reversed` say, and
    `reverses_txn_id` is what lets each name the other.

    `price` is null for the kinds `need_px` does not demand it on, and `split_ratio` is
    null for everything but a `split`. A `dividend`'s `price` is the per-share cash amount
    rather than a price the share traded at.
    """

    txn_id: int
    account_id: int
    trade_date: str
    kind: str
    fold_effect: str
    stops_the_fold: bool
    reverses_txn_id: int | None
    quantity: str
    price: str | None
    fee: str
    currency: str
    split_ratio: str | None


class TxnListOut(TypedDict):
    """One instrument's ledger, newest first, and never a refusal about the fold.

    It answers whatever `txn` holds and **cannot 422**: the rows it exists to display are
    the rows that make the fold refuse, so a shared failure mode would make the
    explanation unreachable exactly when it is wanted.

    It *can* refuse about the **subject**, with the two kinds `/v1/pnl` and
    `/v1/holdings/{symbol}` use, because "there is no such instrument" is one fact
    however many endpoints are asked it.

    `txns` is top-level, because a list nested inside an object leaves the 32KB
    tool-result cap with nothing to trim.
    """

    symbol: str | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    txns: list[TxnRowOut]


@dataclass(frozen=True, slots=True)
class TxnListResult:
    symbol: str | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    txns: tuple[TxnRowOut, ...]

    def as_json(self) -> TxnListOut:
        return {
            "symbol": self.symbol,
            "available": self.available,
            "unavailable_kind": self.unavailable_kind,
            "unavailable_reason": self.unavailable_reason,
            "txns": list(self.txns),
        }


async def _resolve_scope_symbol(
    conn: AsyncConnection, symbol: str
) -> instrument_store.Instrument | None:
    """The instrument a URL segment names, or `None`, meaning `unknown_symbol`.

    One helper because three endpoints ask it, matched case-insensitively by
    `resolve_symbols` -- a person types `aapl` and the table holds `AAPL`, and a URL gets
    typed by hand more often than a query parameter does.

    A deactivated instrument resolves. `unknown_symbol` says "this deployment has never
    had one of these", and answering it about something somebody is holding would send
    them to hunt a data defect -- while `/holdings` went on listing the position and
    linking here. The flag rides on the row instead and the page labels it.
    """
    return (await instrument_store.resolve_symbols(conn, [symbol])).get(symbol)


def _scope_refusal(kind: str, reason: str) -> tuple[str, str]:
    """Validate a scope refusal against the closed set, and return it unchanged.

    Cheap, and it is the guard that makes `SCOPE_UNAVAILABLE_KINDS` closed rather than
    merely commented: a kind with no catalogue message renders as a vague sentence nobody
    wrote, because the frontend falls back rather than printing the token on the page.
    """
    if kind not in SCOPE_UNAVAILABLE_KINDS:  # pragma: no cover - a programming error
        raise ValueError(f"unknown scope refusal {kind!r}; expected {SCOPE_UNAVAILABLE_KINDS}")
    return kind, reason


async def get_holding(
    conn: AsyncConnection,
    client: Redis,
    *,
    user_id: int,
    symbol: str,
    account_id: int | None = None,
    as_of: date | None = None,
    policy: valuation.StalePolicy | None = None,
    now: datetime | None = None,
) -> HoldingResult:
    """Everything the ledger and the feed know about one instrument's position.

    **The row is picked out of the whole portfolio's valuation rather than computed for
    one instrument**, because two of its fields are shares of portfolio-wide
    denominators -- see `_value_whole_portfolio`. The detail page and the list page
    cannot disagree, being the same object.

    Raises `ledger.UnfoldableTxnError` uncaught, as `get_portfolio` does;
    `get_holding_txns` is what still answers underneath the replacement.

    `data_quality` is scoped to **this** holding rather than passed through: a reader on
    AAPL's page should not be told two of ten positions are unpriced when AAPL is one of
    the eight that are. `coverage` therefore reads `1/1` or `0/1`.
    """
    instrument = await _resolve_scope_symbol(conn, symbol)
    if instrument is None:
        kind, reason = _scope_refusal(
            "unknown_symbol", f"no instrument is called {symbol!r}"
        )
        return HoldingResult(
            symbol=None,
            name=None,
            exchange=None,
            asset_class=None,
            # Null, not False. There is no instrument, so "it is switched off" is a claim
            # about a row that does not exist -- the absent-marker-as-a-value hazard.
            instrument_active=None,
            available=False,
            unavailable_kind=kind,
            unavailable_reason=reason,
            as_of=None,
            base_currency=await _base_currency(conn, user_id),
            # The symbol goes in `unresolved` rather than being absent: that field exists
            # for a name a caller supplied that resolved to nothing, and this is the first
            # caller that has ever had one.
            data_quality=DataQuality(requested=1, answered=0, unresolved=(symbol,)),
            position=None,
        )

    result, _instruments = await _value_whole_portfolio(
        conn,
        client,
        user_id=user_id,
        account_id=account_id,
        as_of=as_of,
        policy=policy,
        now=now,
    )
    match = next((row for row in result.rows if row.instrument_id == instrument.id), None)
    if match is None:
        kind, reason = _scope_refusal(
            "not_held_in_scope",
            f"{instrument.display_symbol} exists but is not held in this scope; it may be "
            "held in another account",
        )
        return HoldingResult(
            symbol=instrument.display_symbol,
            name=instrument.name,
            exchange=instrument.exchange,
            asset_class=instrument.asset_class,
            instrument_active=instrument.is_active,
            available=False,
            unavailable_kind=kind,
            unavailable_reason=reason,
            as_of=None,
            base_currency=result.base_currency,
            data_quality=DataQuality(requested=1, answered=0),
            position=None,
        )

    row = _row(match)
    return HoldingResult(
        symbol=instrument.display_symbol,
        name=instrument.name,
        exchange=instrument.exchange,
        asset_class=instrument.asset_class,
        instrument_active=instrument.is_active,
        available=True,
        unavailable_kind=None,
        # `unavailable_reason` at this level is about the **subject**, never about the
        # price. A held instrument that could not be valued is an available holding with an
        # unpriced row, and the row carries its own reason: collapsing the two would make
        # "no such symbol" and "no FX rate for a symbol you do hold" arrive identically,
        # which is the same missing-versus-zero collapse in a third place.
        unavailable_reason=None,
        as_of=match.price_as_of,
        base_currency=result.base_currency,
        data_quality=DataQuality(
            requested=1,
            answered=1 if row.market_value is not None else 0,
            stale=tuple(s for s in result.stale if s == instrument.display_symbol),
            simulated=tuple(s for s in result.simulated if s == instrument.display_symbol),
        ),
        position=row,
    )


async def get_holding_txns(
    conn: AsyncConnection,
    *,
    user_id: int,
    symbol: str,
    account_id: int | None = None,
) -> TxnListResult:
    """One instrument's ledger, newest first, with what the fold does to each row.

    No fold and no prices, so this answers in every state the page can be in -- including
    the one it exists for, where the figures above it were replaced because a row in here
    has no rule.

    An instrument that exists with no rows under this scope **refuses** rather than
    answering an empty list: an empty list says the ledger is empty, which for a symbol
    held in another account is false.

    **The pairing is computed here, over the rows this page is showing.** `fold_effect`
    needs the ledger and not just the row, and these rows are the correct scope because a
    correction is written into its target's own account and instrument -- so one account
    or every account gives the same verdict. A hand-written row breaking that rule reads
    as `unmatched_reversal`, which is the honest answer here: the row it names is not in
    front of the reader.
    """
    instrument = await _resolve_scope_symbol(conn, symbol)
    if instrument is None:
        kind, reason = _scope_refusal(
            "unknown_symbol", f"no instrument is called {symbol!r}"
        )
        return TxnListResult(
            symbol=None,
            available=False,
            unavailable_kind=kind,
            unavailable_reason=reason,
            txns=(),
        )

    entries = await ledger_store.entries_for_instrument(
        conn, user_id=user_id, instrument_id=instrument.id, account_id=account_id
    )
    if not entries:
        kind, reason = _scope_refusal(
            "not_held_in_scope",
            f"{instrument.display_symbol} exists but has no transactions in this scope; it "
            "may be held in another account",
        )
        return TxnListResult(
            symbol=instrument.display_symbol,
            available=False,
            unavailable_kind=kind,
            unavailable_reason=reason,
            txns=(),
        )

    rows = [_as_txn(entry) for entry in entries]
    pairing = ledger.reversal_pairs(rows)
    return TxnListResult(
        symbol=instrument.display_symbol,
        available=True,
        unavailable_kind=None,
        unavailable_reason=None,
        txns=tuple(_txn_row(entry, row, pairing) for entry, row in zip(entries, rows, strict=True)),
    )


def _as_txn(entry: ledger_store.LedgerEntry) -> Txn:
    """One display row as the type the fold takes.

    Rebuilt rather than having the effect decided from `entry.kind` here, because
    `fold_effect` takes a `Txn` and there is then exactly one place that knows a
    correction outranks its kind. `LedgerEntry` stays a separate type for the reason its
    own docstring gives -- it is ordered for display and must never be folded -- and this
    conversion is deliberately not the identity that would erase the distinction.
    """
    return Txn(
        instrument_id=entry.instrument_id,
        kind=entry.kind,
        trade_date=entry.trade_date,
        quantity=entry.quantity,
        price=entry.price,
        fee=entry.fee,
        currency=entry.currency,
        split_ratio=entry.split_ratio,
        txn_id=entry.txn_id,
        reverses_txn_id=entry.reverses_txn_id,
    )


def _txn_row(
    entry: ledger_store.LedgerEntry, row: Txn, pairing: ledger.Pairing
) -> TxnRowOut:
    """Serialize one ledger row, reading the fold's own verdict for the effect."""
    effect = ledger.fold_effect(row, pairing=pairing)
    return {
        "txn_id": entry.txn_id,
        "account_id": entry.account_id,
        "trade_date": entry.trade_date.isoformat(),
        "kind": entry.kind,
        "fold_effect": effect,
        "stops_the_fold": ledger.stops_the_fold(effect),
        "reverses_txn_id": entry.reverses_txn_id,
        "quantity": serialize(entry.quantity),
        "price": _maybe(entry.price),
        "fee": serialize(entry.fee),
        "currency": entry.currency,
        "split_ratio": _maybe(entry.split_ratio),
    }


async def _base_currency(conn: AsyncConnection, user_id: int) -> str:
    """The reporting currency, for the paths that refuse before valuing anything.

    A refusal still declares one, because the page chooses its currency formatting from it
    before it knows whether there are any figures -- the same reason a refused `PnlResult`
    declares a resolution.
    """
    user = await user_store.fetch(conn, user_id=user_id)
    return user["base_currency"] if user else DEFAULT_BASE_CURRENCY
# -- risk metrics ---------------------------------------------------------------
#
# Block 03's third service. `domain/risk_model` does the arithmetic and this does the
# loading, which is the whole of the layering: three consumers -- this DTO, the
# `get_risk_metrics` tool, and eventually the `risk` section of report facts -- read one
# function's return rather than three computations that happen to agree.


# How far back the window reaches, in calendar days. 365 rather than a trading-day count
# because a trading day is a per-exchange fact and `market_clock` does not exist, and
# because the portfolio holds both a 24-hour pair and a US equity, so no single count is
# right for all of it. What matters is that it clears `risk_model.MIN_CORR_OBS` for the
# scarcest instrument: a year of calendar days is about 252 equity sessions.
RISK_WINDOW_DAYS = 365


class InstrumentRiskOut(TypedDict):
    """One holding's volatility and its latest move, or the named reasons there are none.

    Three independent absences and none is the others: `sigma_unavailable` is why this
    estimator produced nothing, `garch_unavailable` is why no GARCH row sits beside it,
    and a null `z_score` follows from the first. A client must not collapse them --
    "waiting for data", "nobody has written it" and "this series never moved" send a
    reader three different places.
    """

    symbol: str
    exchange: str
    adjust_kind: str
    n_obs: int
    sigma_daily: str | None
    sigma_annual: str | None
    sigma_unavailable: str | None
    converged: bool
    garch_unavailable: str | None
    log_return: str | None
    simple_return: str | None
    z_score: str | None
    percentile: str | None


class MetricOut(TypedDict):
    """One portfolio-level figure. `value` and `unavailable_kind` are exclusive.

    `n_obs` counts **observations** (dates in the shared window) and `n_holdings` counts
    **positions**. Two fields rather than one that changes units per row -- see
    `risk_model.Metric` for the defect that split them.
    """

    metric: str
    value: str | None
    unavailable_kind: str | None
    n_obs: int | None
    n_holdings: int | None
    window_days: int | None


class RiskMetricsOut(TypedDict):
    """The wire shape, declared beside the `as_json()` that produces it.

    No endpoint returns this yet, and that is deliberate rather than an omission: Unit 8
    deferred `GET /v1/positions` "until the page that renders it" because an endpoint whose
    wire shape nothing types is a contract with no reader. The declaration is here anyway,
    because the *tool* is a reader -- and when `/reports` arrives the handler annotates
    itself with this and `check_openapi_drift` has a schema to check rather than a `dict`.
    """

    as_of: str
    base_currency: str
    window_days: int
    window_start: str
    common_days: int
    # The loss quantile `var95_1d` and `es95_1d` are taken at, as a fraction. A field
    # rather than something a reader infers from those two names, because the name is not
    # a value: `numeric_verify` harvests leaf values, so the 95 in "1-day 95%
    # value-at-risk" had no source in the result and a correct answer was withheld over
    # it. Every other parameter of this block is already explicit; this one was not.
    var_confidence: str
    unadjusted: list[str]
    data_quality: DataQualityOut
    instruments: list[InstrumentRiskOut]
    metrics: list[MetricOut]


@dataclass(frozen=True, slots=True)
class InstrumentRisk:
    symbol: str
    exchange: str
    adjust_kind: str
    vol: risk_model.VolEstimate
    move: risk_model.Anomaly

    def as_json(self) -> InstrumentRiskOut:
        return {
            "symbol": self.symbol,
            "exchange": self.exchange,
            "adjust_kind": self.adjust_kind,
            "n_obs": self.vol.n_obs,
            "sigma_daily": _maybe(self.vol.sigma_daily),
            "sigma_annual": _maybe(self.vol.sigma_annual),
            "sigma_unavailable": self.vol.sigma_unavailable,
            "converged": self.vol.converged,
            "garch_unavailable": self.vol.garch_unavailable,
            "log_return": _maybe(self.move.log_return),
            "simple_return": _maybe(self.move.simple_return),
            "z_score": _maybe(self.move.z_score),
            "percentile": _maybe(self.move.percentile),
        }


@dataclass(frozen=True, slots=True)
class RiskMetricsResult:
    """The risk block for one scope, at one date.

    `unadjusted` names the symbols whose returns came from the `raw` series because no
    `back` series exists for them -- see `_return_series` for why that is a substitution
    worth stating and not one worth hiding.

    `var_confidence` is a field rather than a constant `as_json` reaches for, and that is
    the same rule `FxConversion` follows by carrying its rate's date: a result states the
    parameter it was computed under, so a reader is never re-deriving it from a module
    default that may since have moved.
    """

    as_of: date
    base_currency: str
    window_days: int
    window_start: date
    common_days: int
    var_confidence: Decimal
    unadjusted: tuple[str, ...]
    data_quality: DataQuality
    instruments: tuple[InstrumentRisk, ...]
    metrics: tuple[risk_model.Metric, ...]

    def as_json(self) -> RiskMetricsOut:
        return {
            "as_of": self.as_of.isoformat(),
            "base_currency": self.base_currency,
            "window_days": self.window_days,
            "window_start": self.window_start.isoformat(),
            "common_days": self.common_days,
            "var_confidence": serialize(self.var_confidence),
            "unadjusted": list(self.unadjusted),
            "data_quality": self.data_quality.as_json(),
            "instruments": [i.as_json() for i in self.instruments],
            "metrics": [
                {
                    "metric": m.metric,
                    "value": _maybe(m.value),
                    "unavailable_kind": m.unavailable_kind,
                    "n_obs": m.n_obs,
                    "n_holdings": m.n_holdings,
                    "window_days": m.window_days,
                }
                for m in self.metrics
            ],
        }


async def _return_series(
    conn: AsyncConnection,
    instrument_ids: Sequence[int],
    start: date,
    end: date,
) -> tuple[dict[int, list[tuple[date, Decimal]]], dict[int, str]]:
    """Log returns per instrument over the window, and which series each came from.

    **`back` is asked for first and is the only series a return may be built from where
    one exists.** A raw series carries a discontinuity at every split and ex-dividend
    date, so a real 10:1 becomes a -90% day and takes the sigma, every z score and every
    correlation with it. `domain/risk_model` is handed numbers and cannot check which
    series produced them, so the check is here.

    **Where no `back` series exists the `raw` one is used and the substitution is
    reported.** Writing `back` rows for crypto instead would assert a re-adjustment
    nobody performed. The fallback is safe for a reason specific to what is missing: the
    instruments without a `back` series are the crypto ones, they have no corporate
    actions, so their raw returns are their adjusted returns -- an identity rather than
    an approximation.

    The symbols come back so the caller can put them on the wire, because a reader
    comparing an equity's sigma with a pair's is entitled to know the two were built from
    differently-provenanced series.
    """
    if not instrument_ids:
        return {}, {}
    closes = await bar_store.daily_closes(
        conn, instrument_ids, start, end, adjust_kind=BACK
    )
    kinds = {i: BACK for i in closes}
    missing = [i for i in instrument_ids if i not in closes]
    if missing:
        for instrument_id, points in (
            await bar_store.daily_closes(conn, missing, start, end, adjust_kind=RAW)
        ).items():
            closes[instrument_id] = points
            kinds[instrument_id] = RAW

    # Every requested instrument gets an entry, empty where it has no bars at all.
    # `daily_closes` deliberately omits those -- its docstring says an empty list "invites a
    # mean over nothing" -- but `domain/risk_model.common_window` needs to *see* the holding
    # to refuse on its behalf: it empties the shared window for an instrument with no
    # returns, precisely so a position cannot be quietly left out of a portfolio figure it
    # is part of. Omitting the key instead made `avg_pairwise_corr` report
    # `not_enough_holdings` for a two-holding portfolio where one holding had no history,
    # which names the wrong problem and sends a reader to look at the ledger.
    out: dict[int, list[tuple[date, Decimal]]] = {i: [] for i in instrument_ids}
    for instrument_id, points in closes.items():
        returns = risk_model.log_returns([close for _, close in points])
        # The first close yields no return, so the dates line up from the second bar. Zip
        # the *later* date with each return: a return is the move ending on that day, and
        # pairing it with the earlier date would date every move one session early and
        # shift the whole matrix against any other series with a different calendar.
        out[instrument_id] = list(
            zip([day for day, _ in points[1:]], returns, strict=True)
        )
    return out, kinds


async def get_risk_metrics(
    conn: AsyncConnection,
    client: Redis,
    *,
    user_id: int,
    account_id: int | None = None,
    as_of: date | None = None,
    window_days: int = RISK_WINDOW_DAYS,
    now: datetime | None = None,
) -> RiskMetricsResult:
    """Volatility, the latest move and the portfolio block, for one scope.

    `as_of` defaults to yesterday in UTC through `ingest_poll.settled_utc_day`, because a
    bar for today does not exist until the session closes -- a window ending today is one
    whose last point is missing for every equity, and mixing a settled close with a live
    tick puts two kinds of figure in one series.

    Deliberately **not** the bar poller's rule, which is
    `market_clock.last_settled_session` asked per instrument. A portfolio spans venues, so
    there is no exchange here to ask; venue-agnostic and one day conservative is the
    honest answer for a scope that is not a venue.

    **The weights come from the portfolio's own valuation, not a second one**, so a
    concentration here agrees with the weights `/holdings` renders. It also means
    `weights` is withheld exactly when the board withholds it, all-or-nothing, and
    `portfolio_risk` reports `weights_withheld` rather than computing a concentration of
    whichever part of the money happened to have a price.

    An unfoldable ledger raises, as everywhere on this path: a risk block over a silently
    smaller position set is a set of figures about a portfolio the user does not have.
    """
    moment = now or datetime.now(UTC)
    end = as_of or ingest_poll.settled_utc_day(moment)
    start = end - timedelta(days=window_days)

    valued, instruments = await _value_whole_portfolio(
        conn,
        client,
        user_id=user_id,
        account_id=account_id,
        as_of=end,
        policy=None,
        now=moment,
    )

    # Only positions actually held. A row folded to zero has no weight and no risk to
    # describe, and leaving it in would put a holding nobody owns into the correlation
    # matrix and drag the common window back to whenever it was sold.
    rows = [r for r in valued.rows if r.quantity != 0]
    ids = [r.instrument_id for r in rows]

    series_by_id, kinds = await _return_series(conn, ids, start, end)

    # Withheld all-or-nothing, and read off the valuation rather than recomputed: `weight`
    # is None for every row or for none, which is the condition `value_positions` already
    # applies when any holding could not be priced.
    weights: dict[int, Decimal] | None = None
    if rows and all(r.weight is not None for r in rows):
        weights = {r.instrument_id: r.weight for r in rows if r.weight is not None}

    risk = risk_model.portfolio_risk(series_by_id, weights, window_days=window_days)

    per_instrument: list[InstrumentRisk] = []
    for row in rows:
        returns = [value for _, value in series_by_id.get(row.instrument_id, ())]
        vol = risk_model.estimate_vol(row.instrument_id, returns)
        per_instrument.append(
            InstrumentRisk(
                symbol=row.symbol,
                exchange=row.exchange,
                # A holding with no bars at all has no series to have come from, and
                # naming one would claim a provenance for figures that are all absent.
                adjust_kind=kinds.get(row.instrument_id, ""),
                vol=vol,
                move=risk_model.anomaly(row.instrument_id, returns, vol.sigma_daily),
            )
        )

    held_symbols = {r.symbol for r in rows}
    unadjusted = tuple(
        sorted(
            instruments[i].display_symbol
            for i, kind in kinds.items()
            if kind == RAW and i in instruments
        )
    )
    return RiskMetricsResult(
        as_of=end,
        base_currency=valued.base_currency,
        window_days=window_days,
        window_start=start,
        common_days=risk.common_days,
        var_confidence=risk_model.VAR_CONFIDENCE_RATIO,
        unadjusted=unadjusted,
        # `answered` counts the holdings a sigma could be stated for, which is the
        # question this DTO is about -- not how many could be priced, which is
        # `get_portfolio`'s coverage and a different fact about the same rows.
        data_quality=DataQuality(
            requested=len(rows),
            answered=sum(1 for i in per_instrument if i.vol.sigma_daily is not None),
            # Scoped to the rows this result actually describes, not to the whole
            # valuation. `valued.stale` covers every row the fold produced, including
            # positions closed to zero -- and those are deliberately not in `instruments`,
            # so passing it through named a symbol that appears nowhere else in the
            # payload. That is the shape ARCHITECTURE already records for the holding
            # detail page ("`data_quality` on a holding is scoped to *that* holding"), and
            # the earlier instance where this one field had two producers that disagreed.
            stale=tuple(s for s in valued.stale if s in held_symbols),
            simulated=tuple(s for s in valued.simulated if s in held_symbols),
            unresolved=tuple(
                sorted(i.symbol for i in per_instrument if i.vol.n_obs == 0)
            ),
        ),
        instruments=tuple(per_instrument),
        metrics=risk.metrics,
    )


# -- the price series -----------------------------------------------------------
#
# `get_bars` was absent rather than stubbed, and this module's docstring says why: no page
# and no tool asked for a raw bar series. `/holdings/{symbol}` asked, so it exists now.

# Why a price series could not be given, as a closed set. The two scope members are shared
# with every other endpoint that takes a symbol, because "no such instrument" is one fact
# however many things are asked it; `no_history` is this endpoint's own and is not the same
# as an empty list -- an instrument with no bars in the window is a gap in the data, and an
# empty `points` would read as a market that did not trade.
BARS_UNAVAILABLE_KINDS = (*SCOPE_UNAVAILABLE_KINDS, "no_history")

# How far back each range reaches, reusing the vocabulary `/v1/pnl` already put on the wire
# rather than inventing a second one. `1D` and `1H` are absent on purpose: this series is
# daily closes, and a range shorter than a day has no points to give -- so those fall back
# to the default the way an unknown range does, which is `parseRange`'s tolerance and not a
# new one.
BARS_RANGE_DAYS = {"1W": 7, "1M": 30, "1Y": 365}
BARS_DEFAULT_RANGE = "1M"
# The whole captured history, for `since`. Three years is what `backfill_daily_bars.py`
# fetches, and asking for more costs nothing because the query is bounded by what exists.
BARS_SINCE_DAYS = 3653


class BarPointOut(TypedDict):
    day: str
    close: str


class BarsOut(TypedDict):
    symbol: str | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    # Which series this is. `raw` always, today, and on the wire anyway: a client that
    # overlays a cost basis has to know whether the prices it is drawing were adjusted,
    # and inferring it from the endpoint's name is how the two come to disagree.
    adjust_kind: str
    currency: str | None
    # The oldest point, which is what an `as_of` over many prices means everywhere else
    # here -- except that for a series the reader can see both ends, so this is the newest
    # and is named for what it is.
    through: str | None
    points: list[BarPointOut]


@dataclass(frozen=True, slots=True)
class BarsResult:
    symbol: str | None
    available: bool
    unavailable_kind: str | None
    unavailable_reason: str | None
    adjust_kind: str
    currency: str | None
    through: str | None
    points: tuple[BarPointOut, ...]

    def as_json(self) -> BarsOut:
        return {
            "symbol": self.symbol,
            "available": self.available,
            "unavailable_kind": self.unavailable_kind,
            "unavailable_reason": self.unavailable_reason,
            "adjust_kind": self.adjust_kind,
            "currency": self.currency,
            "through": self.through,
            "points": list(self.points),
        }


def _no_bars(symbol: str | None, kind: str, reason: str) -> BarsResult:
    if kind not in BARS_UNAVAILABLE_KINDS:  # pragma: no cover - a programming error
        raise ValueError(f"unknown bars refusal {kind!r}; expected {BARS_UNAVAILABLE_KINDS}")
    return BarsResult(
        symbol=symbol,
        available=False,
        unavailable_kind=kind,
        unavailable_reason=reason,
        adjust_kind=RAW,
        currency=None,
        through=None,
        points=(),
    )


async def get_bars(
    conn: AsyncConnection,
    *,
    user_id: int,
    symbol: str,
    range_name: str = BARS_DEFAULT_RANGE,
    through: date | None = None,
) -> BarsResult:
    """One instrument's daily closes over a window. What it traded at.

    **`raw`, and that is the whole decision this function makes.** `domain/types` says
    valuation marks against `raw` and returns read `back`, and a price chart is the first
    thing here that is neither: it is a picture of what the instrument traded at, and those
    are the raw prices. `back` is continuous across a split and is *not* a price anybody
    could have paid -- Alpaca's is total-return, so it is not even a price series.

    The cost of choosing `raw` is real and is the caller's to carry: NVDA's 10:1 of
    2024-06-10 is a cliff from 1208.88 to 121.79 in this series, and a cost basis drawn
    across it compares a post-split average against pre-split prices. That is a question
    about a *baseline*, not about the prices, so it is decided where the baseline is drawn
    rather than by adjusting the series into something that never traded.

    **No `account_id`.** A price is a fact about the instrument, not about a holding, so
    scoping it would imply the series differs per account -- and `not_held_in_scope`, which
    the other symbol endpoints answer, is not a thing that can be true of a price.
    `unknown_symbol` is the only scope refusal reachable here, and it stays in the shared
    set because it is the same fact.

    An unknown range falls back and an unknown symbol refuses, the asymmetry
    `get_period_pnl` states: a range is a view preference, a subject is what the answer is
    about.
    """
    instrument = await _resolve_scope_symbol(conn, symbol)
    if instrument is None:
        kind, reason = _scope_refusal(
            "unknown_symbol", f"no instrument in this deployment is called {symbol!r}"
        )
        return _no_bars(None, kind, reason)

    end = through or datetime.now(UTC).date()
    days = BARS_RANGE_DAYS.get(range_name, BARS_SINCE_DAYS if range_name == SINCE_HOLD else None)
    if days is None:
        days = BARS_RANGE_DAYS[BARS_DEFAULT_RANGE]
    start = end - timedelta(days=days)

    series = (
        await bar_store.daily_closes(conn, [instrument.id], start, end, adjust_kind=RAW)
    ).get(instrument.id, [])
    if not series:
        return _no_bars(
            instrument.display_symbol,
            "no_history",
            f"no daily bars for {instrument.display_symbol} between {start} and {end}",
        )

    return BarsResult(
        symbol=instrument.display_symbol,
        available=True,
        unavailable_kind=None,
        unavailable_reason=None,
        adjust_kind=RAW,
        currency=instrument.currency,
        through=series[-1][0].isoformat(),
        points=tuple(
            {"day": day.isoformat(), "close": serialize(close)} for day, close in series
        ),
    )
