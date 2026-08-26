"""Period performance: external flows, time-weighted return, and what changed.

Pure, zero I/O, and the numeric half of Block 07 section 2's `facts`. The other
half is assembly, and that lives in `services/report.py` because its inputs are
service DTOs -- `domain/` may import neither `app.services` nor `app.store`, and
both import-linter contracts in `pyproject.toml` say so.

## There is no cash account, and that decides the whole model

`txn.kind` is one of `buy sell dividend split fee transfer_in transfer_out`. None
of them is a deposit or a withdrawal, and there is no cash instrument, so this
ledger records **positions only**. The single coherent reading of that is:

> every transaction's cash leg is an external flow.

Buying is capital arriving, selling is capital leaving, a dividend is cash
leaving the invested pot into a pocket this system cannot see. That is not a
simplification of a richer model -- it is the only model the data supports, and
naming it is cheaper than letting a reader assume the other one.

The direct consequence is that a return computed here is a **return on invested
capital, not on wealth**. If a user really funds Tuesday's purchase from
Monday's dividend, this books an outflow and then an inflow; they net exactly,
but the cash idling in between is invisible, so there is no cash drag in the
figure. Say so rather than pretend it away.

## Why a dividend is an outflow, which looks wrong until it does not

Market value already fell by the ex-dividend price drop. Treating the cash as
flow-zero would therefore print a real dividend as a loss. Booking it as an
outflow is what puts it back:

    r = (MV_end - MV_start - net_flow) / capital
      = (-drop - (-cash)) / capital
      = 0   when the drop and the cash agree

## The denominator is capital at work, not the opening value

The obvious form -- `(MV_end - flow) / MV_start - 1` -- is wrong, and it is
wrong in exactly the case Block 07 section 2.2 point 2 names as the entire reason
this project computes two return figures ("a large purchase inside one month
makes them differ enormously"):

    MV_start 100k, buy 900k, everything gains 1% -> MV_end 1,010k
    naive: (1010 - 900) / 100 - 1 = +9%          wrong by a factor of ten
    here:  C = 100 + 900 = 1000, G = 1010 - 100 - 900 = 10, r = 0.9%... 1%

The gross inflow, not `max(net, 0)`: a day carrying both a buy and a sell has
more capital at work than the net says, and the same-day open-and-close case has
capital at work on a day whose net flow is nearly zero.

## Withheld days lengthen a sub-period, they do not break the chain

A time-weighted return is defined on sub-periods delimited by *valuations*, so a
day the portfolio could not be valued on simply makes one sub-period longer, with
the flows inside it aggregated. That is exact rather than an approximation. What
is **not** recoverable is a missing *boundary*: an opening or closing valuation
that was withheld leaves the chain with nothing to anchor to, and the caller is
told so with its own token rather than handed a number over a shorter window.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext

from app.domain.ledger import reversal_pairs
from app.domain.series import (
    DayValuation,
    SeriesPoint,
    positions_on,
    rate_on,
    value_as_of,
    value_on,
)
from app.domain.types import InstrumentRef, Position, Txn

# The scale a return lands on. Eight places, matching the `ratio` DOMAIN
# (`numeric(12,8)`, migration 001) and `risk_model.RATIO_PLACES`. Deliberately not
# aliased to either: this is a report figure and the reason it has eight places is
# that the schema it may one day be stored in has eight, which is a fact about the
# database rather than about statistics.
RETURN_PLACES = Decimal("1E-8")

# Working precision for the linked product. A month is about thirty divisions
# compounded, and the default 28 significant digits is where that silently drifts.
# `ledger._divide` made the same call for the same reason and its property test is
# what found the drift.
_WORKING_PRECISION = 60

# What a flow calculation can refuse to answer, and each one sends a reader
# somewhere different. Kept here rather than in the services token tuple because
# `risk_model` owns its absences the same way -- services folds these in, and a
# domain module that had to import a services constant would invert the layering.
TWR_UNAVAILABLE_KINDS: tuple[str, ...] = (
    # Fewer than two stated valuations: there is no sub-period to chain at all.
    "insufficient_valuations",
    # The opening or closing valuation was withheld, so the window has no anchor.
    "valuation_withheld",
    # Every sub-period had zero capital at work. A portfolio that held nothing has
    # no return -- and it emphatically does not have a return of zero.
    "no_capital_at_risk",
    # A transaction's currency had no published rate on its own trade date, so its
    # flow cannot be stated in the base currency.
    "fx_rate_missing",
)

# The kinds `fold_positions` accepts, which is therefore the set that can reach a flow
# calculation at all. `fee` raises in `domain/ledger.py` long before this module sees it.
#
# The two **transfers** used to raise there and no longer do, and they are the clearest
# external flows in the set: shares arriving from another broker are capital entering the
# portfolio, and shares leaving are capital withdrawn. A time-weighted return exists
# precisely to not count either as performance, so a set that had kept refusing them would
# have made a custody change look like a gain. `_flow_of` needed no new branch to say so
# -- see its docstring.
#
# A **reversal** used to raise there too and no longer does. A matched pair is removed
# from the fold, which means both halves are removed from the flows as well -- and that
# removal is this module's own job, because `daily_flows` reads the ledger directly
# rather than through `fold_positions`. An *unmatched* reversal still raises, so it still
# cannot reach here.
_FLOW_KINDS = frozenset(
    {"buy", "sell", "dividend", "split", "transfer_in", "transfer_out"}
)


@dataclass(frozen=True, slots=True)
class DayFlow:
    """One day's external flows, in the base currency.

    `net` and `gross_in` are separate quantities and not two views of one. `net`
    is what left or entered the portfolio on balance; `gross_in` is how much
    capital was put to work, which is larger whenever a day holds a purchase and a
    sale at once. The return arithmetic needs both, in different places.

    `dividends` and `fees` are **memo lines**. They are not addends of anything on
    this record and they are already inside the realised figure -- `ledger._dividend`
    adds `quantity * price - fee` straight into `realized_pnl`, and `_sell`
    subtracts the fee from it. They exist so a report can print what a period paid
    out and what it cost, and adding them to a total double-counts.
    """

    day: date
    net: Decimal
    gross_in: Decimal
    dividends: Decimal
    fees: Decimal


@dataclass(frozen=True, slots=True)
class TwrResult:
    """A time-weighted return, or the reason there is not one.

    Exactly one of `twr` and `unavailable_kind` is set, asserted rather than
    documented -- the same shape and the same reason as `risk_model.Metric`. A
    return of `None` beside a `None` reason would be the missing-versus-zero
    failure one layer up from the number it is about.
    """

    twr: Decimal | None
    unavailable_kind: str | None
    net_flow: Decimal
    sub_periods: int

    def __post_init__(self) -> None:
        if (self.twr is None) == (self.unavailable_kind is None):
            raise ValueError(
                "a TwrResult carries a return or a reason, never both and never "
                f"neither: twr={self.twr!r} unavailable_kind={self.unavailable_kind!r}"
            )
        if self.unavailable_kind is not None and self.unavailable_kind not in TWR_UNAVAILABLE_KINDS:
            raise ValueError(
                f"unknown reason {self.unavailable_kind!r}; expected one of "
                f"{TWR_UNAVAILABLE_KINDS}"
            )


@dataclass(frozen=True, slots=True)
class PositionChange:
    """One holding that opened or closed inside the window.

    `realized_change` is the realised result the ledger booked over the window, in
    the **instrument's** currency -- `Position.realized_pnl` is not converted and
    this does not convert it either, because doing so silently here is how a figure
    acquires a currency nobody labelled it with.
    """

    instrument_id: int
    symbol: str
    quantity_end: Decimal
    realized_change: Decimal


def _flow_of(txn: Txn) -> tuple[Decimal, Decimal, Decimal]:
    """One transaction's `(net, gross_in, dividend_cash)` in its own currency.

    `buy` and `sell` share one expression rather than branching on the kind,
    because `Txn.quantity` is signed and `domain/types` says outright that anything
    folding these must add the quantity and never read the direction off the kind.
    A sale is a negative purchase and the arithmetic already knows it.

    **The two transfers fall into that same expression and need no branch**, which is
    worth stating because adding one is the tempting change. `sign_in` and `sign_out`
    give a transfer in a positive quantity and a transfer out a negative one, so the
    signed product already reports the first as capital entering and the second as
    capital withdrawn -- which is exactly what a time-weighted return has to neutralise.
    A branch here would be a second copy of arithmetic that is already right, and the
    copy is the one that goes stale.

    What the transfers *do* depend on is a price, and `need_px` does not require one for
    them. A priceless transfer would report a flow of just the commission, so
    `check_entry` demands the price at the form and `ledger._transfer_out` calls
    `_price_of` for rows that arrived another way.
    """
    if txn.kind not in _FLOW_KINDS:  # pragma: no cover - ledger refuses these first
        raise ValueError(
            f"{txn.kind!r} has no flow rule; domain/ledger.fold_positions refuses it "
            f"before this module is reached. Expected one of {sorted(_FLOW_KINDS)}"
        )
    if txn.kind == "split":
        # A split moves no cash. Its fee is still capital that left the pocket and
        # never appears in market value, so it is a flow in and a drag on return.
        return txn.fee, txn.fee, Decimal(0)
    if txn.kind == "dividend":
        # `txn.quantity` is the share count the dividend was paid on, not a
        # position delta -- `ledger._dividend` says so and a test asserts it. The
        # cash received leaves the invested pot, hence the sign.
        cash = txn.quantity * (txn.price or Decimal(0))
        return txn.fee - cash, txn.fee, cash
    consideration = txn.quantity * (txn.price or Decimal(0)) + txn.fee
    gross_in = consideration if consideration > 0 else Decimal(0)
    return consideration, gross_in, Decimal(0)


def daily_flows(
    txns_by_account: Mapping[object, Sequence[Txn]],
    fx: Mapping[str, Mapping[date, Decimal]],
    base_currency: str,
    days: Sequence[date],
) -> tuple[tuple[DayFlow, ...], tuple[str, ...]]:
    """Every day's external flow over `days`, and the currencies that had no rate.

    One record per day in `days`, including the days nothing happened -- a caller
    chaining sub-periods needs to index by day rather than search, and a day with
    no flow is a real answer rather than a gap.

    Each transaction is converted at **its own trade date's** rate, carried forward
    like every other rate read in this package. That is the invariant
    `fx_rate.rate_date` exists for, and it is the single easiest thing to get wrong
    in a multi-currency portfolio.

    A currency with no usable rate is **named and the day is still emitted**,
    because the caller decides what an unconvertible flow means: it is fatal to a
    return and merely a footnote to a memo line.

    ## Corrected rows are removed in pairs, and the pairing runs over the whole account

    This used to skip any row with `is_reversal` set, which was correct while the fold
    refused corrections outright and became a new way to be wrong the moment it stopped:
    the reversing row was ignored and **the row it corrects was still counted**, so a
    period return kept a flow for a purchase that never happened.

    `reversal_pairs` runs per account over that account's entire sequence, not over the
    days in `wanted`. That is not a micro-optimisation avoided -- `days` is a **window**
    rather than a prefix, so a purchase inside the window whose correction was typed
    after it would keep its flow if the pairing were computed from the rows this loop
    happens to visit.
    """
    wanted = set(days)
    net: dict[date, Decimal] = {day: Decimal(0) for day in days}
    gross: dict[date, Decimal] = {day: Decimal(0) for day in days}
    paid: dict[date, Decimal] = {day: Decimal(0) for day in days}
    fees: dict[date, Decimal] = {day: Decimal(0) for day in days}
    missing: set[str] = set()

    for txns in txns_by_account.values():
        corrected = reversal_pairs(txns).removed
        for txn in txns:
            if txn.txn_id in corrected or txn.trade_date not in wanted:
                continue
            if txn.kind not in _FLOW_KINDS:
                continue
            rate = rate_on(fx, txn.currency, base_currency, txn.trade_date)
            if rate is None:
                missing.add(txn.currency)
                continue
            flow, gross_in, cash = _flow_of(txn)
            net[txn.trade_date] += flow * rate
            gross[txn.trade_date] += gross_in * rate
            paid[txn.trade_date] += cash * rate
            fees[txn.trade_date] += txn.fee * rate

    flows = tuple(
        DayFlow(day=day, net=net[day], gross_in=gross[day], dividends=paid[day], fees=fees[day])
        for day in days
    )
    return flows, tuple(sorted(missing))


def linked_twr(
    points: Sequence[SeriesPoint],
    flows: Sequence[DayFlow],
    *,
    expect_first: date | None = None,
    expect_last: date | None = None,
    fx_incomplete: bool = False,
) -> TwrResult:
    """Chain the daily sub-period returns into one time-weighted figure.

    `points` are the days that could be stated, ascending; `flows` covers every day
    of the window whether or not it produced a point. `expect_first` and
    `expect_last` are the window's own bounds, and supplying them is what turns "we
    valued a shorter window" into a refusal instead of a quietly different number.

    The sub-period between two consecutive points absorbs every flow **after** the
    earlier point up to and including the later one, half-open at the start for the
    same reason sessions are: a flow on the opening day is capital the opening
    valuation already contains.
    """
    if fx_incomplete:
        return TwrResult(None, "fx_rate_missing", Decimal(0), 0)
    if len(points) < 2:
        return TwrResult(None, "insufficient_valuations", Decimal(0), 0)
    if expect_first is not None and points[0].day != expect_first:
        return TwrResult(None, "valuation_withheld", Decimal(0), 0)
    if expect_last is not None and points[-1].day != expect_last:
        return TwrResult(None, "valuation_withheld", Decimal(0), 0)

    by_day = {flow.day: flow for flow in flows}
    net_total = sum((flow.net for flow in flows), Decimal(0))

    with localcontext() as ctx:
        ctx.prec = _WORKING_PRECISION
        product = Decimal(1)
        priced = 0
        for earlier, later in zip(points, points[1:], strict=False):
            span_net = Decimal(0)
            span_gross = Decimal(0)
            day = earlier.day + timedelta(days=1)
            while day <= later.day:
                flow = by_day.get(day)
                if flow is not None:
                    span_net += flow.net
                    span_gross += flow.gross_in
                day += timedelta(days=1)
            capital = earlier.market_value + span_gross
            if capital == 0:
                # No capital was at work, so this stretch has no return to
                # contribute. An identity factor, never a zero return -- the two
                # would be indistinguishable in the product and they are not the
                # same claim.
                continue
            gain = later.market_value - earlier.market_value - span_net
            product *= Decimal(1) + gain / capital
            priced += 1

        if priced == 0:
            return TwrResult(None, "no_capital_at_risk", net_total, 0)
        linked = product - Decimal(1)

    return TwrResult(linked.quantize(RETURN_PLACES), None, net_total, priced)


def realized_change(
    txns_by_account: Mapping[object, Sequence[Txn]],
    instruments: Mapping[int, InstrumentRef],
    fx: Mapping[str, Mapping[date, Decimal]],
    base_currency: str,
    days: Sequence[date],
) -> tuple[Decimal | None, tuple[str, ...]]:
    """The realised result booked over the window, converted day by day.

    `days` must start one day **before** the period, so the first day inside it has
    something to be a change from.

    Converted per day rather than once at the end, because `Position.realized_pnl`
    is a running total in the instrument's own currency and applying the closing
    rate to the whole of it would price July's realised gain at July 31st's rate.
    Block 03's rule is the rate of the period, and this is what obeying it looks
    like when the underlying figure is cumulative.

    Only days on which the realised total actually moved need a rate, so a missing
    rate refuses only when it would have changed the answer.
    """
    if len(days) < 2:
        return Decimal(0), ()

    total = Decimal(0)
    missing: set[str] = set()
    previous = positions_on(txns_by_account, days[0])
    for day in days[1:]:
        current = positions_on(txns_by_account, day)
        for instrument_id, position in current.items():
            before = previous.get(instrument_id)
            delta = position.realized_pnl - (before.realized_pnl if before else Decimal(0))
            if delta == 0:
                continue
            instrument = instruments.get(instrument_id)
            if instrument is None:
                missing.add(f"instrument:{instrument_id}")
                continue
            rate = rate_on(fx, instrument.currency, base_currency, day)
            if rate is None:
                missing.add(instrument.currency)
                continue
            total += delta * rate
        previous = current

    if missing:
        return None, tuple(sorted(missing))
    return total, ()


def attribution_weights(
    txns_by_account: Mapping[object, Sequence[Txn]],
    instruments: Mapping[int, InstrumentRef],
    closes: Mapping[int, Mapping[date, Decimal]],
    fx: Mapping[str, Mapping[date, Decimal]],
    base_currency: str,
    days: Sequence[date],
) -> dict[int, Decimal]:
    """Each holding's mean share of the portfolio over the days that could be stated.

    The mean of daily shares, not the share of the mean: a position held for half
    the period should read as roughly half its held weight, which the first gives
    and the second does not.

    Days the portfolio could not be valued on are skipped rather than treated as
    zero weight -- `value_on` is all-or-nothing, so a skipped day is one nobody can
    speak for, and counting it as zero would drag every weight toward nothing.
    """
    sums: dict[int, Decimal] = {}
    counted = 0
    for day in days:
        valued: DayValuation = value_on(
            positions_on(txns_by_account, day), instruments, closes, fx, base_currency, day
        )
        if valued.market is None or not valued.market or valued.value_by_instrument is None:
            continue
        counted += 1
        for instrument_id, value in valued.value_by_instrument.items():
            sums[instrument_id] = sums.get(instrument_id, Decimal(0)) + value / valued.market

    if counted == 0:
        return {}
    return {
        instrument_id: (total / counted).quantize(RETURN_PLACES)
        for instrument_id, total in sums.items()
    }


def position_diff(
    txns_by_account: Mapping[object, Sequence[Txn]],
    instruments: Mapping[int, InstrumentRef],
    opened_before: date,
    closed_by: date,
) -> tuple[tuple[PositionChange, ...], tuple[PositionChange, ...], int]:
    """What opened, what closed, and how many holdings were left. `(opened, closed, count_end)`.

    `opened_before` is the day the window opens *from* -- one day before the period,
    so a purchase on the first day reads as an opening rather than as a holding that
    was always there.

    A holding whose quantity was zero at the start and zero at the end appears in
    neither list even if it was bought and sold inside the window. That is a real
    gap and it is named rather than papered over: the ledger keeps a `Position` row
    for a closed holding, so the realised figure is not lost, but a round trip
    inside one period is invisible to a diff of two endpoints. Naming it costs a
    sentence; discovering it from a report costs trust.
    """
    start: Mapping[int, Position] = positions_on(txns_by_account, opened_before)
    end: Mapping[int, Position] = positions_on(txns_by_account, closed_by)

    opened: list[PositionChange] = []
    closed: list[PositionChange] = []
    for instrument_id in sorted(set(start) | set(end)):
        before = start.get(instrument_id)
        after = end.get(instrument_id)
        held_before = before is not None and before.quantity != 0
        held_after = after is not None and after.quantity != 0
        if held_before == held_after:
            continue
        instrument = instruments.get(instrument_id)
        symbol = instrument.symbol if instrument else f"instrument:{instrument_id}"
        change = PositionChange(
            instrument_id=instrument_id,
            symbol=symbol,
            quantity_end=after.quantity if after else Decimal(0),
            realized_change=(after.realized_pnl if after else Decimal(0))
            - (before.realized_pnl if before else Decimal(0)),
        )
        (opened if held_after else closed).append(change)

    count_end = sum(1 for position in end.values() if position.quantity != 0)
    return tuple(opened), tuple(closed), count_end


def instrument_period_return(
    closes: Mapping[date, Decimal],
    fx: Mapping[str, Mapping[date, Decimal]],
    currency: str,
    base_currency: str,
    opened_before: date,
    closed_by: date,
) -> Decimal | None:
    """One instrument's own close-to-close return over the window, in base currency.

    Deliberately **the market's return, not the position's.** A return on the
    position is ill-defined for anything bought part-way through -- there is no
    single denominator -- while the market reading is always computable wherever
    two closes exist, and it is what a reader wants beside a contribution figure:
    "this holding moved 14.9%, and its share of the portfolio turned that into
    1.82 points". The two answer different questions and only one of them is
    always answerable.

    Converted at each end's own rate, so a holding that rose in its own currency
    while that currency fell reads as the smaller number a base-currency investor
    actually saw. `None` where either end cannot be priced.
    """
    opening = value_as_of(closes, opened_before)
    closing = value_as_of(closes, closed_by)
    if opening is None or closing is None or opening == 0:
        return None
    opening_rate = rate_on(fx, currency, base_currency, opened_before)
    closing_rate = rate_on(fx, currency, base_currency, closed_by)
    if opening_rate is None or closing_rate is None:
        return None
    with localcontext() as ctx:
        ctx.prec = _WORKING_PRECISION
        moved = (closing * closing_rate) / (opening * opening_rate) - Decimal(1)
    return moved.quantize(RETURN_PLACES)
