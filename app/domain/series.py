"""Unrealised P&L over time, and each holding's contribution to it. Pure, zero I/O.

`page-portfolio.md`'s two v2 chart blocks, which were blocked on daily history rather
than on this code: the baseline series plots **unrealised P&L** rather than net worth,
because average cost moves on every buy and a horizontal cost line is wrong after the
second purchase.

## Every term of the arithmetic moves, which is why this is not one multiplication

Unrealised P&L on day D is `quantity_D * close_D - cost_basis_D`, converted, and all
three of those change through the window. So the ledger is re-folded **as of each day**
-- `ledger.fold_positions` already takes an `as_of` for exactly this -- and the cost
basis comes out of that same fold rather than being carried from today backwards.

**Per account, then summed.** `merge_positions` at every point in the series, not only at
the end. Unit 13's finding is not a property of the final fold: a split is an event on the
instrument, so each account holding it carries its own row, and folding the flat ledger
applies the ratio once per row to one running position. The demo ledger's NVDA 10:1 sits
in two accounts inside the window, so a flat fold would show ten times the shares from
2024-06-10 onward -- internally consistent and plausible, which is the hard kind of wrong.

**`adjust_kind` is `raw`, and the caller must pass raw closes.** The ledger records the
quantities and prices as traded, pre-split, with a split row doing the adjusting. Pairing
that with a back-adjusted series would apply the corporate action twice, in opposite
directions. This module cannot check which series it was handed, so the requirement is
stated here and asserted in the service that loads them.

## A day this cannot state is withheld, never partial

If any held instrument has no usable close for a day -- before its first bar, or a gap
longer than `CARRY_FORWARD_DAYS` -- that day produces **no point**, and the count of such
days is reported. Plotting the rest would draw a line that dips whenever an instrument's
history starts, which reads as a loss. Section 6's rule about incomplete totals applies to
a series one point at a time.

A weekend is not a gap. A close is carried forward, because the portfolio's value on a
Sunday is real -- and a portfolio holding both AAPL and BTCEUR meets a closed exchange and
an open one on the same date, so "only trading days" is not a property of the portfolio.

## The intraday series is a separate function, and the ledger is why

`intraday_series` walks the minutes of one UTC day. It folds the ledger **once** rather
than per point, and that is not an optimisation: `txn` carries a `trade_date` and **no
time**, so within a session the quantity is genuinely unknown at minute granularity. A
session containing a transaction therefore cannot be stated at all and the caller is told
so -- folding as of the day's end would show a purchase from midnight, folding as of the
day before would hide it, and both are inventions.

Everything else follows from minute bars being **sparse**. A minute with no bar is a
minute nothing printed, not a minute without a price, so the last known price is carried
forward across it -- unbounded within the session, seeded from the prior settled close.
That is what values a holding whose exchange is shut: AAPL between 00:00 and 13:30 UTC is
worth its last close, and saying so is the whole reason a full session can be drawn while
`1H` cannot. An hour may contain no session at all for most of the money; a day contains
one of each.

The consequence to be honest about rather than hide: a flat stretch of the intraday line
has two causes -- a shut market and a quiet minute -- and without `market_clock` this
module cannot tell them apart. It reports neither as a gap, because in both cases the
price is known; the copy above the chart is where that ambiguity is named.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.domain.ledger import fold_positions, merge_positions, reversal_pairs
from app.domain.types import InstrumentRef, Position, Txn

# How far a close or a rate may be carried forward before the day is withheld instead.
# Longer than any weekend plus a holiday, and short enough that a dead feed produces gaps
# rather than a flat line. It is deliberately **not** aliased to
# `staleness.CLOSE_MAX_AGE_DAYS`: that one answers "may this close be presented as a
# current price", which is a different question with its own reasons to move.
CARRY_FORWARD_DAYS = 7


class IntradaySessionUnstatable(Exception):
    """A session whose intraday quantities cannot be known, so no series exists for it.

    Raised rather than returned as an empty series, for the reason the ledger raises on a
    `transfer_in`: an empty series and a series that must not be drawn are different
    things, and the caller has to say which one it met. The one cause today is a
    transaction dated inside the session -- `txn.trade_date` has no time of day.
    """


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    """One day's totals, in the base currency. Every field is stated or the day is absent."""

    day: date
    market_value: Decimal
    cost_basis: Decimal
    unrealized: Decimal


@dataclass(frozen=True, slots=True)
class IntradayPoint:
    """One minute's totals, in the base currency.

    `at` is the minute, and unlike `SeriesPoint.day` it genuinely is an instant. A daily
    point is a date because the provider gives no close time and inventing one would be our
    clock wearing the provider's -- a minute bar's key *is* its instant, so there is nothing
    to invent here.
    """

    at: datetime
    market_value: Decimal
    cost_basis: Decimal
    unrealized: Decimal


@dataclass(frozen=True, slots=True)
class IntradaySeries:
    points: tuple[IntradayPoint, ...]
    base_currency: str
    session: date
    # Minutes inside the session that could not be stated. Same reasoning as
    # `PnlSeries.withheld_days`: one is a history that starts mid-session, six hundred is a
    # holding with no price at all, and the number is the difference.
    withheld_minutes: int
    incomplete: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Contribution:
    """One instrument's share of the window's change in unrealised P&L.

    `amount` is the instrument's own unrealised P&L at the last stated point minus its
    value at the first -- **not** its percentage change, because `page-portfolio.md` ranks
    by absolute contribution on purpose: "a 2% holding up 8% outranks NVDA on a percent
    list and contributes nothing to the answer *why did today move*".

    A position not held at the start of the window contributes its whole unrealised figure,
    since its unrealised P&L was zero when it was not held. `held_at_start` says which case
    this is, because a reader comparing two bars deserves to know that one of them is a new
    position rather than a move.
    """

    instrument_id: int
    symbol: str
    amount: Decimal
    held_at_start: bool


@dataclass(frozen=True, slots=True)
class PnlSeries:
    points: tuple[SeriesPoint, ...]
    contributions: tuple[Contribution, ...]
    base_currency: str
    # Days inside the window that could not be stated, and why there is a count rather
    # than a flag: one missing day at the start of a year-long window is a history that
    # begins late, and two hundred is a feed that is not there.
    withheld_days: tuple[date, ...]
    # The instruments that withheld at least one day, so a caller can name them. A count
    # alone sends a reader looking for a cause the series does not carry.
    incomplete: tuple[str, ...]


def value_as_of(
    by_day: Mapping[date, Decimal], day: date, *, carry_days: int = CARRY_FORWARD_DAYS
) -> Decimal | None:
    """The value for `day`, or the most recent one within `carry_days` before it.

    Walks back a day at a time rather than scanning, because the map is sparse and small
    and the bound is what makes the loop finite. `None` means the day cannot be stated --
    never zero, which would read as a price of nothing.
    """
    for back in range(carry_days + 1):
        value = by_day.get(day - timedelta(days=back))
        if value is not None:
            return value
    return None


def rate_on(
    fx: Mapping[str, Mapping[date, Decimal]], currency: str, base: str, day: date
) -> Decimal | None:
    """The rate to convert `currency` into `base` on `day`, or None.

    Public since Unit 29, because `domain/performance.py` converts a flow at its
    own trade date and must use this rule rather than a second copy of it. The
    carry-forward window and the identity case are both rules, and two copies of a
    rule drift.

    The identity is 1 and needs no table. Everything else is the **period's** rate rather
    than today's, which is the invariant `fx_rate.rate_date` exists for and the single
    easiest thing to get wrong in a multi-currency portfolio.
    """
    if currency == base:
        return Decimal(1)
    published = fx.get(currency)
    if published is None:
        return None
    return value_as_of(published, day)


def positions_on(
    txns_by_account: Mapping[object, Sequence[Txn]], day: date
) -> dict[int, Position]:
    """The whole portfolio as of `day`: folded per account, then summed.

    Public because `services/portfolio` asks it which instruments were actually held on a
    candidate session -- a holding sold to zero in 2024 must not veto a session for want of a
    minute bar, which is the same rule this module already applies per day.

    See the module docstring. The cost of re-folding per day is deliberate and bounded by
    the window: it is O(days * transactions), which for a three-year window over a few
    hundred transactions is well under a second and needs no cache to reason about. A
    running fold that walked forward would be faster and would have to reimplement every
    rule in `ledger.py`, including the refusals.
    """
    return merge_positions(fold_positions(txns, day) for txns in txns_by_account.values())


@dataclass(frozen=True, slots=True)
class DayValuation:
    """One day's totals in the base currency, or a refusal carrying its cause.

    `market`, `cost` and the two per-instrument maps are all-or-nothing together: a day
    this portfolio cannot be fully valued on has no partial reading, because a total
    missing one holding is not a smaller total, it is a different quantity. `missing` is
    filled on **both** paths -- a caller needs to name the instruments whether or not the
    day survived.

    Two per-instrument maps rather than one, and they are not redundant. `unrealized`
    drives the contribution chart, which ranks by how much a holding *moved*; `value`
    drives an attribution weight, which is a holding's share of the total. Deriving
    either from the other needs the cost basis back, so both are returned rather than
    reconstructed by whoever asked second.
    """

    market: Decimal | None
    cost: Decimal | None
    unrealized_by_instrument: Mapping[int, Decimal] | None
    value_by_instrument: Mapping[int, Decimal] | None
    missing: frozenset[str]

    @property
    def stated(self) -> bool:
        """Whether this day can be reported at all."""
        return self.market is not None


def value_on(
    positions: Mapping[int, Position],
    instruments: Mapping[int, InstrumentRef],
    closes: Mapping[int, Mapping[date, Decimal]],
    fx: Mapping[str, Mapping[date, Decimal]],
    base: str,
    day: date,
) -> DayValuation:
    """One day's market value, cost basis and per-instrument figures, or a refusal.

    Public since Unit 29 because a second caller arrived: `domain/performance.py` needs
    a holding's share of the total on each day of a report period, and reimplementing
    this loop there would have had to re-derive three rules that are easy to get subtly
    wrong -- the `quantity == 0` skip, the seven-day carry-forward, and the
    all-or-nothing withhold. One implementation, two callers.
    """
    market = Decimal(0)
    cost = Decimal(0)
    unrealized: dict[int, Decimal] = {}
    values: dict[int, Decimal] = {}
    missing: set[str] = set()

    for instrument_id, position in positions.items():
        if position.quantity == 0:
            # A closed position holds no value and its cost basis is zero. It cannot
            # withhold a day, and it must not: a portfolio that sold something in 2024
            # would otherwise lose every point after the sale.
            continue
        instrument = instruments.get(instrument_id)
        if instrument is None:
            missing.add(f"instrument:{instrument_id}")
            continue
        close = value_as_of(closes.get(instrument_id, {}), day)
        rate = rate_on(fx, instrument.currency, base, day)
        if close is None or rate is None:
            missing.add(instrument.symbol)
            continue
        value = position.quantity * close * rate
        basis = position.cost_basis * rate
        market += value
        cost += basis
        unrealized[instrument_id] = value - basis
        values[instrument_id] = value

    if missing:
        return DayValuation(None, None, None, None, frozenset(missing))
    return DayValuation(market, cost, unrealized, values, frozenset())


def unrealized_series(
    txns_by_account: Mapping[object, Sequence[Txn]],
    instruments: Mapping[int, InstrumentRef],
    closes: Mapping[int, Mapping[date, Decimal]],
    fx: Mapping[str, Mapping[date, Decimal]],
    base_currency: str,
    days: Sequence[date],
) -> PnlSeries:
    """The series, and each instrument's contribution to its change.

    `closes` must be the **raw** series, per the module docstring. `days` is every calendar
    day the caller wants a point for, in order; the caller owns the range because a range
    is a product decision (`1W`, `1M`, `since hold`) and this function is arithmetic.
    """
    if any(later < earlier for earlier, later in zip(days, days[1:], strict=False)):
        raise ValueError("days must be in ascending order")

    points: list[SeriesPoint] = []
    withheld: list[date] = []
    incomplete: set[str] = set()
    first_per_instrument: dict[int, Decimal] | None = None
    last_per_instrument: dict[int, Decimal] = {}
    last_positions: Mapping[int, Position] = {}

    for day in days:
        positions = positions_on(txns_by_account, day)
        valued = value_on(positions, instruments, closes, fx, base_currency, day)
        incomplete |= valued.missing
        if (
            valued.market is None
            or valued.cost is None
            or valued.unrealized_by_instrument is None
        ):
            withheld.append(day)
            continue
        points.append(
            SeriesPoint(
                day=day,
                market_value=valued.market,
                cost_basis=valued.cost,
                unrealized=valued.market - valued.cost,
            )
        )
        if first_per_instrument is None:
            first_per_instrument = dict(valued.unrealized_by_instrument)
        last_per_instrument = dict(valued.unrealized_by_instrument)
        last_positions = positions

    contributions = _contributions(
        first_per_instrument or {}, last_per_instrument, last_positions, instruments
    )
    return PnlSeries(
        points=tuple(points),
        contributions=contributions,
        base_currency=base_currency,
        withheld_days=tuple(withheld),
        incomplete=tuple(sorted(incomplete)),
    )


def _contributions(
    first: Mapping[int, Decimal],
    last: Mapping[int, Decimal],
    positions: Mapping[int, Position],
    instruments: Mapping[int, InstrumentRef],
) -> tuple[Contribution, ...]:
    """Ranked by absolute contribution, descending, with the sign kept.

    Only instruments held at the **end** appear. One sold during the window moved the
    realised figure rather than the unrealised one, and putting it in a chart of unrealised
    contributions would answer a question nobody asked with a number from another column.
    """
    out: list[Contribution] = []
    for instrument_id, value in last.items():
        instrument = instruments.get(instrument_id)
        if instrument is None or instrument_id not in positions:
            continue
        started = instrument_id in first
        out.append(
            Contribution(
                instrument_id=instrument_id,
                symbol=instrument.symbol,
                amount=value - first.get(instrument_id, Decimal(0)),
                held_at_start=started,
            )
        )
    out.sort(key=lambda item: (-abs(item.amount), item.symbol))
    return tuple(out)


def session_minutes(session: date) -> list[datetime]:
    """Every minute of one UTC day, 1,440 of them, oldest first.

    Every minute rather than only the minutes something traded, so the x axis is uniform in
    time. A axis built from the minutes that have bars would compress a quiet hour into a few
    pixels and stretch a busy one, which makes the shape of the line a function of trading
    volume rather than of value.
    """
    start = datetime(session.year, session.month, session.day, tzinfo=UTC)
    return [start + timedelta(minutes=i) for i in range(1440)]


def intraday_series(
    txns_by_account: Mapping[object, Sequence[Txn]],
    instruments: Mapping[int, InstrumentRef],
    minute_closes: Mapping[int, Mapping[datetime, Decimal]],
    prior_closes: Mapping[int, Decimal],
    rates: Mapping[str, Decimal],
    base_currency: str,
    session: date,
) -> IntradaySeries:
    """Unrealised P&L minute by minute across one UTC day.

    `prior_closes` is the settled close each instrument entered the session with, and it is a
    **required input rather than an optional fallback**: without it a holding whose exchange
    opens at 13:30 has no value for the first 810 minutes, and a series that started
    two-thirds of the way through the day would be a different window from the one asked for.

    `rates` is one rate per currency for the whole session, because `fx_rate` publishes daily
    and an intraday rate does not exist in this system. That is a real limitation and not a
    rounding: a foreign holding's intraday line moves with its price only, and the currency
    is held at the session's rate. The daily series converts each day at *that day's* rate,
    which is the same rule applied at the resolution the data has.

    Raises `UnfoldableTxnError` through `fold_positions` for a kind with no rule, same as the
    daily path -- a portfolio that cannot be folded has no series at either resolution.

    A row removed as half of a matched correction does not count as a transaction dated in
    the session. It did not happen, so it cannot make the session unstatable -- and the
    pairing has to be done here rather than left to `positions_on`, because this scan
    reads the rows itself before any fold sees them.
    """
    for txns in txns_by_account.values():
        corrected = reversal_pairs(txns).removed
        for txn in txns:
            if txn.txn_id in corrected:
                continue
            if txn.trade_date == session:
                # Not a conservatism. `txn` has no time of day, so the quantity held at
                # 10:00 is unknowable; the honest answer is that this session has no
                # intraday series, and the caller turns it into a stated refusal.
                raise IntradaySessionUnstatable(
                    f"a transaction is dated {session}, and txn carries no time of day, so "
                    "the quantity held during the session cannot be stated"
                )

    positions = positions_on(txns_by_account, session)
    held = {i: p for i, p in positions.items() if p.quantity != 0}

    # The running price per instrument, seeded from the close it entered the session with.
    # `None` means it has neither a prior close nor a bar yet, which is the only way a minute
    # goes unstated.
    running: dict[int, Decimal | None] = {i: prior_closes.get(i) for i in held}

    points: list[IntradayPoint] = []
    withheld = 0
    incomplete: set[str] = set()

    for minute in session_minutes(session):
        for instrument_id in held:
            price = minute_closes.get(instrument_id, {}).get(minute)
            if price is not None:
                running[instrument_id] = price

        market = Decimal(0)
        cost = Decimal(0)
        missing = False
        for instrument_id, position in held.items():
            instrument = instruments.get(instrument_id)
            if instrument is None:
                incomplete.add(f"instrument:{instrument_id}")
                missing = True
                continue
            price = running[instrument_id]
            rate = Decimal(1) if instrument.currency == base_currency else rates.get(
                instrument.currency
            )
            if price is None or rate is None:
                incomplete.add(instrument.symbol)
                missing = True
                continue
            market += position.quantity * price * rate
            cost += position.cost_basis * rate

        if missing:
            withheld += 1
            continue
        points.append(
            IntradayPoint(
                at=minute, market_value=market, cost_basis=cost, unrealized=market - cost
            )
        )

    return IntradaySeries(
        points=tuple(points),
        base_currency=base_currency,
        session=session,
        withheld_minutes=withheld,
        incomplete=tuple(sorted(incomplete)),
    )


def calendar_days(start: date, end: date) -> list[date]:
    """Every day in the closed range, which is what the series is indexed by.

    Calendar days rather than trading days, and the reason is in the module docstring: a
    portfolio holding both an equity and a coin meets a closed exchange and an open one on
    the same date, so "trading day" is not a property the portfolio has. The equity's close
    is carried forward across the weekend and the coin's is not carried at all.
    """
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def series_range(days: Iterable[date]) -> tuple[date, date] | None:
    ordered = sorted(days)
    return (ordered[0], ordered[-1]) if ordered else None
