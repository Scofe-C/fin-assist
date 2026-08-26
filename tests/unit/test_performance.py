"""Flows and the time-weighted return.

The reason this file leads with a purchase rather than with a happy path: the
obvious return formula, `(MV_end - flow) / MV_start - 1`, is right on every case
you would think to try by hand and wrong by a factor of ten on the one case Block
07 section 2.2 point 2 names as the entire reason the report computes two return
figures. It was in this unit's approved plan and a review caught it. So the first
test here is that case, and it asserts both the right answer and the wrong one --
because an assertion that only pins the right value would still pass if somebody
later "simplified" the denominator into a formula that happens to agree on the
fixture.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain.performance import (
    TWR_UNAVAILABLE_KINDS,
    DayFlow,
    TwrResult,
    attribution_weights,
    daily_flows,
    linked_twr,
    position_diff,
    realized_change,
)
from app.domain.series import SeriesPoint
from app.domain.types import InstrumentRef, Txn

D1 = date(2026, 7, 1)
D2 = date(2026, 7, 2)
D3 = date(2026, 7, 3)


def point(day: date, market: str, cost: str = "0") -> SeriesPoint:
    value = Decimal(market)
    basis = Decimal(cost)
    return SeriesPoint(day=day, market_value=value, cost_basis=basis, unrealized=value - basis)


def flow(day: date, net: str = "0", gross_in: str = "0") -> DayFlow:
    return DayFlow(
        day=day,
        net=Decimal(net),
        gross_in=Decimal(gross_in),
        dividends=Decimal(0),
        fees=Decimal(0),
    )


# -- the case the naive denominator gets wrong --------------------------------


def test_a_large_purchase_inside_the_period_does_not_inflate_the_return():
    """100k, a 900k purchase, and a 1 per cent day is 1 per cent -- not 9.

    Capital at work is 1,000k, so a 10k gain is 1%. Dividing the gain by the
    *opening* value instead prices a whole portfolio's move as if only the opening
    stake had earned it.
    """
    result = linked_twr(
        [point(D1, "100000"), point(D2, "1010000")],
        [flow(D1), flow(D2, net="900000", gross_in="900000")],
    )
    assert result.twr == Decimal("0.01000000")
    assert result.twr != Decimal("0.09")
    assert result.unavailable_kind is None
    assert result.net_flow == Decimal("900000")


def test_a_full_liquidation_at_a_gain_reads_as_that_gain():
    result = linked_twr(
        [point(D1, "100000"), point(D2, "0")],
        [flow(D1), flow(D2, net="-101000")],
    )
    assert result.twr == Decimal("0.01000000")


def test_opening_a_position_from_nothing_prices_against_the_capital_put_in():
    """There is no opening value to divide by, and the answer is still defined."""
    result = linked_twr(
        [point(D1, "0"), point(D2, "1050")],
        [flow(D1), flow(D2, net="1000", gross_in="1000")],
    )
    assert result.twr == Decimal("0.05000000")


def test_a_position_opened_and_closed_on_one_day_is_priced_on_gross_capital():
    """Net flow is nearly zero here, and net flow is not what was at risk.

    This is why `gross_in` is a field rather than `max(net, 0)`: both readings give
    the same number on a day with one transaction and disagree completely on a day
    with two.
    """
    result = linked_twr(
        [point(D1, "0"), point(D2, "0")],
        [flow(D1), flow(D2, net="-50", gross_in="1000")],
    )
    assert result.twr == Decimal("0.05000000")


def test_a_dividend_day_is_flat_rather_than_a_loss():
    """Market value fell by the payout, and the payout left as a flow. Net: nothing.

    Treating the cash as flow-zero would print a real dividend as a loss, which is
    the failure the outflow convention exists to prevent.
    """
    result = linked_twr(
        [point(D1, "100"), point(D2, "99")],
        [flow(D1), flow(D2, net="-1")],
    )
    assert result.twr == Decimal("0")


def test_a_fee_on_a_purchase_shows_up_as_a_drag():
    """Capital in that never becomes market value is a loss, and a small one."""
    result = linked_twr(
        [point(D1, "100"), point(D2, "110")],
        [flow(D1), flow(D2, net="10.5", gross_in="10.5")],
    )
    assert result.twr is not None
    assert result.twr < 0
    assert result.twr == (Decimal("-0.5") / Decimal("110.5")).quantize(Decimal("1E-8"))


def test_a_flat_month_links_to_exactly_zero():
    """Thirty compounded divisions and the answer is `0`, not `1E-30`.

    The precision test. `Decimal` arithmetic is exact only while the result fits the
    context, and a linked product is where a default context silently stops being
    enough -- `ledger._divide` learned the same thing from a property test.
    """
    days = [D1 + timedelta(days=offset) for offset in range(31)]
    result = linked_twr([point(day, "1000") for day in days], [flow(day) for day in days])
    assert result.twr == Decimal("0")
    assert result.sub_periods == 30


# -- what it refuses, and why each refusal is its own token --------------------


def test_a_day_that_could_not_be_valued_lengthens_a_sub_period_rather_than_breaking_it():
    """A gap is a longer sub-period, and its flows still count.

    Asserted by equality against the ungapped chain: if the missing day carried no
    flow, dropping it must not change the answer at all.
    """
    gapped = linked_twr(
        [point(D1, "1000"), point(D3, "1100")],
        [flow(D1), flow(D2), flow(D3)],
    )
    whole = linked_twr(
        [point(D1, "1000"), point(D2, "1050"), point(D3, "1100")],
        [flow(D1), flow(D2), flow(D3)],
    )
    assert gapped.twr == whole.twr == Decimal("0.10000000")


def test_a_withheld_boundary_refuses_rather_than_answering_over_a_shorter_window():
    """The one gap that is not recoverable, and the whole reason `expect_first` exists.

    Without the bound the chain would happily answer over D2..D3 and call it the
    period's return -- a different quantity wearing the right label, which is worse
    than a refusal.
    """
    result = linked_twr(
        [point(D2, "1000"), point(D3, "1100")],
        [flow(D1), flow(D2), flow(D3)],
        expect_first=D1,
        expect_last=D3,
    )
    assert result.twr is None
    assert result.unavailable_kind == "valuation_withheld"


def test_a_portfolio_that_held_nothing_has_no_return_rather_than_a_return_of_zero():
    result = linked_twr([point(D1, "0"), point(D2, "0")], [flow(D1), flow(D2)])
    assert result.twr is None
    assert result.unavailable_kind == "no_capital_at_risk"


def test_one_valuation_is_not_a_period():
    result = linked_twr([point(D1, "1000")], [flow(D1)])
    assert result.unavailable_kind == "insufficient_valuations"


def test_an_unconvertible_flow_refuses_the_whole_return():
    result = linked_twr(
        [point(D1, "1000"), point(D2, "1100")],
        [flow(D1), flow(D2)],
        fx_incomplete=True,
    )
    assert result.unavailable_kind == "fx_rate_missing"


def test_a_result_carries_a_return_or_a_reason_and_never_both():
    with pytest.raises(ValueError, match="never both"):
        TwrResult(Decimal("0.01"), "no_capital_at_risk", Decimal(0), 1)
    with pytest.raises(ValueError, match="never both"):
        TwrResult(None, None, Decimal(0), 0)
    with pytest.raises(ValueError, match="unknown reason"):
        TwrResult(None, "made_up", Decimal(0), 0)


def test_every_reason_is_in_the_closed_set():
    assert set(TWR_UNAVAILABLE_KINDS) == {
        "insufficient_valuations",
        "valuation_withheld",
        "no_capital_at_risk",
        "fx_rate_missing",
    }


# -- flows out of the ledger --------------------------------------------------


def txn(kind: str, quantity: str, price: str | None = "10", fee: str = "0", day: date = D1) -> Txn:
    return Txn(
        instrument_id=1,
        kind=kind,
        trade_date=day,
        quantity=Decimal(quantity),
        price=Decimal(price) if price is not None else None,
        fee=Decimal(fee),
        currency="USD",
        split_ratio=Decimal(2) if kind == "split" else None,
    )


def test_a_purchase_and_a_sale_share_one_expression_because_quantity_is_signed():
    """No branch on the kind. `domain/types` says outright that nothing may."""
    flows, missing = daily_flows(
        {1: [txn("buy", "10"), txn("sell", "-4")]}, {}, "USD", [D1]
    )
    assert missing == ()
    assert flows[0].net == Decimal("60")
    assert flows[0].gross_in == Decimal("100")


def test_a_transfer_is_a_flow_and_not_performance():
    """The reason `_FLOW_KINDS` had to widen with the fold, in one assertion.

    A transfer in is capital entering the portfolio and a transfer out is capital
    withdrawn -- neither is a result. Left out of this set they would have raised; left
    out of the *flows* while inside the fold they would have shown up as market value
    appearing from nowhere, which a time-weighted return would have reported as a gain.
    That is the failure this test exists for, and it is the one a reader would have
    believed: a large transfer in on a flat day reads as a very good day.

    The two share the `buy`/`sell` expression and take opposite signs from
    `sign_in`/`sign_out`, so this also pins that no branch was added for them.
    """
    incoming, missing = daily_flows({1: [txn("transfer_in", "10", price="95.50")]}, {}, "USD", [D1])
    assert missing == ()
    assert incoming[0].net == Decimal("955.00")
    assert incoming[0].gross_in == Decimal("955.00")
    assert incoming[0].dividends == Decimal("0"), "an arrival is not income"

    outgoing, _ = daily_flows({1: [txn("transfer_out", "-10", price="95.50")]}, {}, "USD", [D1])
    assert outgoing[0].net == Decimal("-955.00")
    assert outgoing[0].gross_in == Decimal("0")


def test_a_dividend_is_an_outflow_and_leaves_the_position_alone():
    flows, _ = daily_flows({1: [txn("dividend", "100", price="0.5")]}, {}, "USD", [D1])
    assert flows[0].net == Decimal("-50")
    assert flows[0].dividends == Decimal("50")
    assert flows[0].gross_in == Decimal("0")


def test_a_split_moves_no_cash_but_its_fee_is_still_capital():
    flows, _ = daily_flows({1: [txn("split", "0", price=None, fee="2")]}, {}, "USD", [D1])
    assert flows[0].net == Decimal("2")
    assert flows[0].gross_in == Decimal("2")
    assert flows[0].fees == Decimal("2")


def test_a_day_with_nothing_on_it_still_gets_a_record():
    """A caller chains by day and needs to index rather than search."""
    flows, _ = daily_flows({}, {}, "USD", [D1, D2, D3])
    assert [item.day for item in flows] == [D1, D2, D3]
    assert all(item.net == 0 for item in flows)


def test_a_matched_correction_removes_both_flows_and_not_just_its_own():
    """The bug this replaced a test for, rather than a rename of it.

    The old version skipped any row with `is_reversal` set and asserted the correction
    carried no flow. That was right while the fold refused corrections outright, and it
    became a new way to be wrong the moment the fold started removing them in pairs: the
    correction was ignored and **the purchase it corrects was still counted**, so a period
    return kept the capital of a trade that never happened.

    So the assertion is about the pair. Both flows go, and the day nets to zero -- and the
    purchase alone is asserted to net to something, or this would pass with the flow
    calculation deleted.
    """
    original = Txn(
        instrument_id=1,
        kind="buy",
        trade_date=D1,
        quantity=Decimal("10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="USD",
        txn_id=1,
    )
    correction = Txn(
        instrument_id=1,
        kind="sell",
        trade_date=D1,
        quantity=Decimal("-10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="USD",
        txn_id=2,
        reverses_txn_id=1,
    )

    flows, _ = daily_flows({1: [original, correction]}, {"USD": {D1: Decimal(1)}}, "USD", [D1])
    assert flows[0].net == Decimal(0)
    assert flows[0].gross_in == Decimal(0)

    alone, _ = daily_flows({1: [original]}, {"USD": {D1: Decimal(1)}}, "USD", [D1])
    assert alone[0].net == Decimal("100")


def test_a_correction_outside_the_window_still_removes_the_flow_inside_it():
    """`days` is a window, not a prefix, and the pairing must not be computed from it.

    A purchase on the first day of the window, corrected a week after the window closes.
    Pairing over only the rows this window visits would find no correction and keep the
    flow -- which is the same window-versus-prefix mistake in a second place, and the
    reason `reversal_pairs` runs over the whole account.
    """
    original = Txn(
        instrument_id=1,
        kind="buy",
        trade_date=D1,
        quantity=Decimal("10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="USD",
        txn_id=1,
    )
    correction = Txn(
        instrument_id=1,
        kind="sell",
        trade_date=D3,
        quantity=Decimal("-10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="USD",
        txn_id=2,
        reverses_txn_id=1,
    )

    flows, _ = daily_flows(
        {1: [original, correction]}, {"USD": {D1: Decimal(1)}}, "USD", [D1]
    )
    assert flows[0].net == Decimal(0)


def test_a_currency_with_no_rate_is_named_and_the_day_still_exists():
    """The caller decides what an unconvertible flow costs. It is fatal to a return
    and a footnote to a memo line, so this reports rather than refuses."""
    foreign = Txn(
        instrument_id=2,
        kind="buy",
        trade_date=D1,
        quantity=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal(0),
        currency="HKD",
    )
    flows, missing = daily_flows({1: [foreign]}, {}, "USD", [D1])
    assert missing == ("HKD",)
    assert flows[0].net == Decimal(0)


def test_a_flow_converts_at_its_own_trade_date_rather_than_the_periods_end():
    """Block 03's rule, and the easiest thing to get wrong in a multi-currency book."""
    foreign = Txn(
        instrument_id=2,
        kind="buy",
        trade_date=D1,
        quantity=Decimal("1"),
        price=Decimal("100"),
        fee=Decimal(0),
        currency="HKD",
    )
    rates = {"HKD": {D1: Decimal("0.10"), D2: Decimal("0.99")}}
    flows, missing = daily_flows({1: [foreign]}, rates, "USD", [D1, D2])
    assert missing == ()
    assert flows[0].net == Decimal("10.00")


# -- the diff, and the round trip it cannot see -------------------------------

APPLE = InstrumentRef(instrument_id=1, symbol="AAPL", exchange="XNAS", currency="USD")
TESLA = InstrumentRef(instrument_id=2, symbol="TSLA", exchange="XNAS", currency="USD")
INSTRUMENTS = {1: APPLE, 2: TESLA}


def test_a_position_opened_inside_the_window_is_reported_as_opened():
    opened, closed, count_end = position_diff(
        {1: [txn("buy", "10", day=D2)]}, INSTRUMENTS, D1, D3
    )
    assert [item.symbol for item in opened] == ["AAPL"]
    assert closed == ()
    assert count_end == 1


def test_a_position_closed_inside_the_window_carries_its_realised_result():
    ledger = {1: [txn("buy", "10", price="10", day=D1), txn("sell", "-10", price="12", day=D2)]}
    opened, closed, count_end = position_diff(ledger, INSTRUMENTS, D1, D3)
    assert opened == ()
    assert [item.symbol for item in closed] == ["AAPL"]
    assert closed[0].realized_change == Decimal("20")
    assert count_end == 0


def test_a_round_trip_inside_the_window_is_invisible_to_the_diff():
    """A documented gap, asserted so it stays documented rather than becoming a surprise.

    Bought and sold between the two endpoints, the holding is absent from both, so a
    diff of endpoints has nothing to report. The realised figure is not lost -- the
    ledger keeps the `Position` row and `pnl.realized` counts it -- but this list
    will not name the holding, and a reader who assumes otherwise is wrong.
    """
    ledger = {1: [txn("buy", "10", price="10", day=D2), txn("sell", "-10", price="12", day=D2)]}
    opened, closed, _ = position_diff(ledger, INSTRUMENTS, D1, D3)
    assert opened == ()
    assert closed == ()


# -- weights ------------------------------------------------------------------


def test_a_weight_is_the_mean_of_daily_shares_not_the_share_of_the_mean():
    """A holding present for half the period reads as about half its held weight."""
    later = Txn(
        instrument_id=2,
        kind="buy",
        trade_date=D3,
        quantity=Decimal("10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="USD",
    )
    ledger = {1: [txn("buy", "10", price="10", day=D1)], 2: [later]}
    closes = {
        1: {D1: Decimal("10"), D2: Decimal("10"), D3: Decimal("10")},
        2: {D1: Decimal("10"), D2: Decimal("10"), D3: Decimal("10")},
    }
    weights = attribution_weights(ledger, INSTRUMENTS, closes, {}, "USD", [D1, D2, D3])
    # AAPL is the whole portfolio on two days and half of it on the third.
    assert weights[1] == Decimal("0.83333333")
    assert weights[2] == Decimal("0.16666667")


def test_a_day_nobody_can_value_is_skipped_rather_than_weighted_at_zero():
    """`value_on` is all-or-nothing, so a skipped day is one nobody can speak for.

    Counting it as zero weight would drag every weight toward nothing and make a
    feed outage look like a portfolio that had been sold.
    """
    ledger = {1: [txn("buy", "10", price="10", day=D1)]}
    closes = {1: {D1: Decimal("10")}}
    # An empty instrument map: every holding is unidentifiable, so every day is
    # withheld. Nothing is weighted at zero and nothing is invented.
    weights = attribution_weights(ledger, {}, closes, {}, "USD", [D1, D2, D3])
    assert weights == {}


# -- realised, converted day by day -------------------------------------------


def test_realised_is_converted_at_the_rate_of_the_day_it_was_booked():
    """Not the closing rate. `Position.realized_pnl` is cumulative and in the
    instrument's own currency, so one conversion at the end prices July's gain at
    July 31st -- which is the rule Block 03 exists to forbid."""
    foreign = InstrumentRef(instrument_id=2, symbol="0700.HK", exchange="XHKG", currency="HKD")
    ledger = {
        1: [
            Txn(
                instrument_id=2,
                kind="sell",
                trade_date=D2,
                quantity=Decimal("-10"),
                price=Decimal("12"),
                fee=Decimal(0),
                currency="HKD",
            )
        ]
    }
    opening = Txn(
        instrument_id=2,
        kind="buy",
        trade_date=D1,
        quantity=Decimal("10"),
        price=Decimal("10"),
        fee=Decimal(0),
        currency="HKD",
    )
    ledger[1].insert(0, opening)
    rates = {"HKD": {D1: Decimal("0.10"), D2: Decimal("0.20"), D3: Decimal("0.99")}}
    total, missing = realized_change(ledger, {2: foreign}, rates, "USD", [D1, D2, D3])
    assert missing == ()
    # 20 HKD realised on D2, at D2's rate of 0.20 -- not D3's 0.99.
    assert total == Decimal("4.00")


def test_a_window_with_no_realised_movement_needs_no_rate_at_all():
    ledger = {1: [txn("buy", "10", price="10", day=D1)]}
    total, missing = realized_change(ledger, INSTRUMENTS, {}, "USD", [D1, D2, D3])
    assert missing == ()
    assert total == Decimal(0)
