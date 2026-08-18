"""`unrealized_series`: the arithmetic, and the four ways a day refuses to be stated.

The interesting assertions are the refusals and the per-account fold. A day's value is two
multiplications; what is hard is that all three terms move, that a split is an event on the
instrument and a fold is per account, and that a day nobody can state must be absent rather
than low.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.series import (
    CARRY_FORWARD_DAYS,
    calendar_days,
    unrealized_series,
)
from app.domain.types import InstrumentRef, Txn

AAPL = InstrumentRef(1, "AAPL", "XNAS", "USD")
NVDA = InstrumentRef(4, "NVDA", "XNAS", "USD")
BTCEUR = InstrumentRef(11, "BTCEUR", "CRYPTO", "EUR")
INSTRUMENTS = {1: AAPL, 4: NVDA, 11: BTCEUR}


def buy(instrument_id: int, day: str, quantity: str, price: str, currency: str = "USD") -> Txn:
    return Txn(
        instrument_id=instrument_id,
        kind="buy",
        trade_date=date.fromisoformat(day),
        quantity=Decimal(quantity),
        price=Decimal(price),
        fee=Decimal(0),
        currency=currency,
    )


def sell(instrument_id: int, day: str, quantity: str, price: str) -> Txn:
    return Txn(
        instrument_id=instrument_id,
        kind="sell",
        trade_date=date.fromisoformat(day),
        quantity=Decimal(quantity),
        price=Decimal(price),
        fee=Decimal(0),
        currency="USD",
    )


def split(instrument_id: int, day: str, ratio: str) -> Txn:
    return Txn(
        instrument_id=instrument_id,
        kind="split",
        trade_date=date.fromisoformat(day),
        quantity=Decimal(0),
        price=None,
        fee=Decimal(0),
        currency="USD",
        split_ratio=Decimal(ratio),
    )


def closes(instrument_id: int, **by_day: str) -> dict[int, dict[date, Decimal]]:
    """`d2026_01_02="110"` reads as a date, because a keyword cannot start with a digit."""
    return {
        instrument_id: {
            date.fromisoformat(day[1:].replace("_", "-")): Decimal(value)
            for day, value in by_day.items()
        }
    }


def test_one_holding_over_three_days():
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100")]},
        INSTRUMENTS,
        closes(1, d2026_01_01="100", d2026_01_02="110", d2026_01_03="90"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 3)),
    )

    assert [point.unrealized for point in series.points] == [
        Decimal(0),
        Decimal(100),
        Decimal(-100),
    ]
    assert [point.cost_basis for point in series.points] == [Decimal(1000)] * 3
    assert series.withheld_days == ()


def test_the_cost_basis_moves_with_a_second_purchase():
    """The reason the chart plots unrealised P&L and not net worth against a cost line.

    A horizontal cost line is wrong from the second buy onward, and this is that fact as
    an assertion: the cost basis steps up on the day of the purchase.
    """
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100"), buy(1, "2026-01-03", "10", "120")]},
        INSTRUMENTS,
        closes(1, d2026_01_01="100", d2026_01_02="100", d2026_01_03="100"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 3)),
    )

    assert [point.cost_basis for point in series.points] == [
        Decimal(1000),
        Decimal(1000),
        Decimal(2200),
    ]
    # Bought above the market, so the last point is a loss on the same close.
    assert series.points[-1].unrealized == Decimal(-200)


def test_a_split_held_in_two_accounts_is_applied_once_per_account_and_not_twice():
    """Unit 13's defect, asserted at every point of the series rather than at the end.

    A split is an event on the **instrument**, so each account holding it carries its own
    row. Folding the flat ledger runs both rows through one running position and applies
    the ratio twice -- four hundred shares against a true forty, with a cost basis that
    reconciles either way because a split conserves it. Only a second account can produce
    it, and a series makes it worse: every point after the split is wrong and every point
    before it is right, which reads like a market event.
    """
    main = [buy(4, "2026-01-01", "20", "1000"), split(4, "2026-01-03", "10")]
    ira = [buy(4, "2026-01-01", "20", "1000"), split(4, "2026-01-03", "10")]

    per_account = unrealized_series(
        {"main": main, "ira": ira},
        INSTRUMENTS,
        closes(4, d2026_01_01="1000", d2026_01_02="1000", d2026_01_03="100"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 3)),
    )
    # 40 shares before, 400 after, at a tenth of the price: value unchanged, and the
    # unrealised figure stays at zero rather than jumping.
    assert [point.market_value for point in per_account.points] == [Decimal(40000)] * 3
    assert [point.unrealized for point in per_account.points] == [Decimal(0)] * 3

    # The flat fold, for contrast: one running position meeting both split rows.
    flat = unrealized_series(
        {"everything": main + ira},
        INSTRUMENTS,
        closes(4, d2026_01_01="1000", d2026_01_02="1000", d2026_01_03="100"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 3)),
    )
    wrong = flat.points[-1].market_value
    assert wrong != per_account.points[-1].market_value
    assert wrong > per_account.points[-1].market_value * 5, (
        "the wrong answer this test exists to distinguish from the right one: a portfolio "
        f"worth {per_account.points[-1].market_value} reported as {wrong}"
    )
    # 220,000 exactly, and the figure is worth writing down because of *why* it is not the
    # 400,000 a reader would predict: `fold_positions` is stable within a trade date, so
    # concatenating two accounts gives buy-split-buy-split rather than buy-buy-split-split
    # -- 20 shares to 200, plus 20, times ten again. The flat fold's answer therefore
    # depends on the order two accounts' rows happen to arrive in, which is a stronger
    # argument for folding per account than any single wrong number.
    assert wrong == Decimal(220000)


def test_a_day_with_no_close_for_a_held_instrument_is_withheld_not_zero():
    """A gap must not read as a crash.

    The alternative is a line that dips to the cost basis on the day a history starts,
    which is indistinguishable from losing everything.
    """
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100")]},
        INSTRUMENTS,
        # Nothing at all for this instrument.
        {},
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 2)),
    )

    assert series.points == ()
    assert series.withheld_days == (date(2026, 1, 1), date(2026, 1, 2))
    assert series.incomplete == ("AAPL",)


def test_a_weekend_carries_the_close_forward():
    """The portfolio's value on a Sunday is real, and the exchange being shut is not a gap."""
    series = unrealized_series(
        {"main": [buy(1, "2026-01-02", "10", "100")]},
        INSTRUMENTS,
        # Friday only; the 3rd and 4th are the weekend.
        closes(1, d2026_01_02="110"),
        {},
        "USD",
        calendar_days(date(2026, 1, 2), date(2026, 1, 4)),
    )

    assert len(series.points) == 3
    assert {point.unrealized for point in series.points} == {Decimal(100)}


def test_a_gap_longer_than_the_carry_forward_window_withholds():
    """A dead feed produces gaps rather than a flat line stretching to today."""
    start = date(2026, 1, 2)
    series = unrealized_series(
        {"main": [buy(1, "2026-01-02", "10", "100")]},
        INSTRUMENTS,
        closes(1, d2026_01_02="110"),
        {},
        "USD",
        calendar_days(start, date(2026, 1, 20)),
    )

    stated = {point.day for point in series.points}
    assert len(stated) == CARRY_FORWARD_DAYS + 1
    assert max(stated).toordinal() - start.toordinal() == CARRY_FORWARD_DAYS
    assert len(series.withheld_days) == 19 - (CARRY_FORWARD_DAYS + 1)


def test_a_closed_position_cannot_withhold_a_day():
    """Selling out in the past must not delete every later point.

    A zero quantity has no value and no cost basis, so it needs no price -- and the naive
    implementation asks for one anyway and withholds the rest of the window.
    """
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100"), sell(1, "2026-01-02", "-10", "120")]},
        INSTRUMENTS,
        # No close after the sale at all.
        closes(1, d2026_01_01="100", d2026_01_02="120"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 10)),
    )

    assert len(series.points) == 10
    assert series.withheld_days == ()
    assert [point.market_value for point in series.points[2:]] == [Decimal(0)] * 8


def test_a_foreign_holding_is_converted_at_the_periods_rate_and_not_todays():
    """The single easiest thing to get wrong in a multi-currency portfolio.

    The rate moves inside the window, and each point has to use its own. Using today's
    rate throughout would make an unchanged EUR position look like it moved.
    """
    series = unrealized_series(
        {"main": [buy(11, "2026-01-01", "2", "50000", currency="EUR")]},
        INSTRUMENTS,
        closes(11, d2026_01_01="50000", d2026_01_02="50000"),
        {"EUR": {date(2026, 1, 1): Decimal("1.10"), date(2026, 1, 2): Decimal("1.20")}},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 2)),
    )

    assert [point.market_value for point in series.points] == [
        Decimal("110000.00"),
        Decimal("120000.00"),
    ]
    # The cost basis is converted at the same day's rate, so an unmoved price with a moved
    # rate shows no unrealised P&L at all -- the FX gain is in both terms and cancels.
    assert [point.unrealized for point in series.points] == [Decimal(0), Decimal(0)]


def test_a_currency_with_no_rate_withholds_the_day_and_names_the_symbol():
    series = unrealized_series(
        {"main": [buy(11, "2026-01-01", "2", "50000", currency="EUR")]},
        INSTRUMENTS,
        closes(11, d2026_01_01="50000"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 1)),
    )

    assert series.points == ()
    assert series.incomplete == ("BTCEUR",)


def test_contributions_rank_by_absolute_amount_and_keep_the_sign():
    """`page-portfolio.md` ranks by absolute contribution, not by percentage change.

    The small holding that doubled must not outrank the large one that moved 3%: the
    question the chart answers is why the total moved.
    """
    txns = [buy(1, "2026-01-01", "100", "100"), buy(4, "2026-01-01", "1", "100")]
    series = unrealized_series(
        {"main": txns},
        INSTRUMENTS,
        {
            **closes(1, d2026_01_01="100", d2026_01_02="97"),
            **closes(4, d2026_01_01="100", d2026_01_02="200"),
        },
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 2)),
    )

    assert [(c.symbol, c.amount) for c in series.contributions] == [
        ("AAPL", Decimal(-300)),
        ("NVDA", Decimal(100)),
    ]
    assert all(c.held_at_start for c in series.contributions)


def test_a_position_opened_inside_the_window_contributes_its_whole_figure_and_says_so():
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100"), buy(4, "2026-01-03", "10", "100")]},
        INSTRUMENTS,
        {
            **closes(1, d2026_01_01="100", d2026_01_02="100", d2026_01_03="100"),
            **closes(4, d2026_01_03="150"),
        },
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 3)),
    )

    by_symbol = {c.symbol: c for c in series.contributions}
    assert by_symbol["NVDA"].amount == Decimal(500)
    assert by_symbol["NVDA"].held_at_start is False
    assert by_symbol["AAPL"].held_at_start is True


def test_an_instrument_sold_during_the_window_is_not_a_contributor():
    """It moved the realised figure, and this chart is about the unrealised one."""
    series = unrealized_series(
        {"main": [buy(1, "2026-01-01", "10", "100"), sell(1, "2026-01-02", "-10", "150")]},
        INSTRUMENTS,
        closes(1, d2026_01_01="100", d2026_01_02="150"),
        {},
        "USD",
        calendar_days(date(2026, 1, 1), date(2026, 1, 2)),
    )

    assert series.contributions == ()


def test_days_out_of_order_are_refused():
    with pytest.raises(ValueError, match="ascending"):
        unrealized_series({}, {}, {}, {}, "USD", [date(2026, 1, 2), date(2026, 1, 1)])


def test_calendar_days_is_inclusive_at_both_ends():
    assert calendar_days(date(2026, 1, 1), date(2026, 1, 1)) == [date(2026, 1, 1)]
    assert len(calendar_days(date(2026, 1, 1), date(2026, 1, 31))) == 31
    with pytest.raises(ValueError, match="is before start"):
        calendar_days(date(2026, 1, 2), date(2026, 1, 1))


def test_an_empty_ledger_produces_stated_zeros_rather_than_withheld_days():
    """Nothing held is a portfolio worth zero, which is a fact and not a gap."""
    series = unrealized_series(
        {}, INSTRUMENTS, {}, {}, "USD", calendar_days(date(2026, 1, 1), date(2026, 1, 2))
    )

    assert [point.unrealized for point in series.points] == [Decimal(0), Decimal(0)]
    assert series.withheld_days == ()
    assert series.contributions == ()
