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
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.domain.ledger import fold_positions, merge_positions
from app.domain.types import InstrumentRef, Position, Txn

# How far a close or a rate may be carried forward before the day is withheld instead.
# Longer than any weekend plus a holiday, and short enough that a dead feed produces gaps
# rather than a flat line. It is deliberately **not** aliased to
# `staleness.CLOSE_MAX_AGE_DAYS`: that one answers "may this close be presented as a
# current price", which is a different question with its own reasons to move.
CARRY_FORWARD_DAYS = 7


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    """One day's totals, in the base currency. Every field is stated or the day is absent."""

    day: date
    market_value: Decimal
    cost_basis: Decimal
    unrealized: Decimal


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


def _as_of(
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


def _rate(
    fx: Mapping[str, Mapping[date, Decimal]], currency: str, base: str, day: date
) -> Decimal | None:
    """The rate to convert `currency` into `base` on `day`, or None.

    The identity is 1 and needs no table. Everything else is the **period's** rate rather
    than today's, which is the invariant `fx_rate.rate_date` exists for and the single
    easiest thing to get wrong in a multi-currency portfolio.
    """
    if currency == base:
        return Decimal(1)
    published = fx.get(currency)
    if published is None:
        return None
    return _as_of(published, day)


def _positions_on(
    txns_by_account: Mapping[object, Sequence[Txn]], day: date
) -> dict[int, Position]:
    """The whole portfolio as of `day`: folded per account, then summed.

    See the module docstring. The cost of re-folding per day is deliberate and bounded by
    the window: it is O(days * transactions), which for a three-year window over a few
    hundred transactions is well under a second and needs no cache to reason about. A
    running fold that walked forward would be faster and would have to reimplement every
    rule in `ledger.py`, including the refusals.
    """
    return merge_positions(fold_positions(txns, day) for txns in txns_by_account.values())


def _value(
    positions: Mapping[int, Position],
    instruments: Mapping[int, InstrumentRef],
    closes: Mapping[int, Mapping[date, Decimal]],
    fx: Mapping[str, Mapping[date, Decimal]],
    base: str,
    day: date,
) -> tuple[Decimal, Decimal, dict[int, Decimal], set[str]] | tuple[None, None, None, set[str]]:
    """One day's market value, cost basis and per-instrument unrealised, or a refusal.

    The fourth element is the set of symbols that could not be stated, and it is filled on
    both paths: a caller needs to name them whether or not this day survived.
    """
    market = Decimal(0)
    cost = Decimal(0)
    per_instrument: dict[int, Decimal] = {}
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
        close = _as_of(closes.get(instrument_id, {}), day)
        rate = _rate(fx, instrument.currency, base, day)
        if close is None or rate is None:
            missing.add(instrument.symbol)
            continue
        value = position.quantity * close * rate
        basis = position.cost_basis * rate
        market += value
        cost += basis
        per_instrument[instrument_id] = value - basis

    if missing:
        return None, None, None, missing
    return market, cost, per_instrument, missing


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
        positions = _positions_on(txns_by_account, day)
        market, cost, per_instrument, missing = _value(
            positions, instruments, closes, fx, base_currency, day
        )
        incomplete |= missing
        if market is None or cost is None or per_instrument is None:
            withheld.append(day)
            continue
        points.append(
            SeriesPoint(day=day, market_value=market, cost_basis=cost, unrealized=market - cost)
        )
        if first_per_instrument is None:
            first_per_instrument = per_instrument
        last_per_instrument = per_instrument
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
