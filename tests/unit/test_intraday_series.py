"""`domain.intraday_series`: one UTC day of minutes, and the three things it refuses.

Pure, no database, no event loop -- the reason `domain/types.py` owns `Txn` and
`InstrumentRef` at all.

What this file is really about is the difference between the two flat lines an intraday
chart can draw. A holding whose exchange is shut is worth its last close, so its stretch is
flat and **stated**; a holding with no price at all cannot be stated and its minutes are
withheld. Both look like nothing happening and only one is a gap.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.series import (
    IntradaySessionUnstatable,
    intraday_series,
    session_minutes,
)
from app.domain.types import InstrumentRef, Txn

AAPL = InstrumentRef(1, "AAPL", "XNAS", "USD")
BTC = InstrumentRef(2, "BTCUSDT", "CRYPTO", "USD")
BTCEUR = InstrumentRef(3, "BTCEUR", "CRYPTO", "EUR")
INSTRUMENTS = {1: AAPL, 2: BTC, 3: BTCEUR}

SESSION = date(2026, 8, 17)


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


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 17, hour, minute, tzinfo=UTC)


def series(**over):
    kwargs = {
        "txns_by_account": {1: [buy(1, "2026-07-01", "10", "100")]},
        "instruments": INSTRUMENTS,
        "minute_closes": {},
        "prior_closes": {1: Decimal("100")},
        "rates": {},
        "base_currency": "USD",
        "session": SESSION,
    }
    kwargs.update(over)
    return intraday_series(**kwargs)


def test_a_session_is_1440_uniform_minutes():
    minutes = session_minutes(SESSION)
    assert len(minutes) == 1440
    assert minutes[0] == at(0, 0)
    assert minutes[-1] == at(23, 59)
    # Uniform in time, not in trading activity: an axis built only from minutes that have
    # bars would compress a quiet hour and stretch a busy one, making the shape of the line
    # a function of volume rather than of value.
    gaps = {minutes[i + 1] - minutes[i] for i in range(len(minutes) - 1)}
    assert gaps == {timedelta(minutes=1)}


def test_a_holding_with_no_bars_all_session_is_still_stated_from_its_prior_close():
    """The whole reason a day can be drawn when an hour cannot.

    AAPL between 00:00 and 13:30 UTC has no bars because its exchange is shut, and it is
    worth its last close throughout -- that is a real value, not a missing one. If this
    withheld those minutes, a mixed portfolio's intraday series would be withheld for two
    thirds of every day and `1D` would be as unbuildable as `1H`.
    """
    result = series()
    assert len(result.points) == 1440
    assert result.withheld_minutes == 0
    assert result.incomplete == ()
    # 10 * 100 - 1000 = 0, all session.
    assert {p.unrealized for p in result.points} == {Decimal(0)}


def test_a_price_is_carried_across_a_minute_that_did_not_print():
    """Minute bars are sparse and a gap is not an absence.

    Measured on the real tape: AAPL answers 865 bars across sixteen hours, not 960. Reading
    a missing minute as a missing price would withhold most of a real session.
    """
    result = series(minute_closes={1: {at(14, 0): Decimal("110"), at(20, 0): Decimal("120")}})
    by_minute = {p.at: p.unrealized for p in result.points}
    assert by_minute[at(13, 59)] == Decimal(0)  # still the prior close
    assert by_minute[at(14, 0)] == Decimal(100)  # 10 * 110 - 1000
    assert by_minute[at(17, 30)] == Decimal(100)  # carried, no bar in between
    assert by_minute[at(23, 59)] == Decimal(200)  # 10 * 120 - 1000
    assert result.withheld_minutes == 0


def test_minutes_before_a_holdings_first_ever_price_are_withheld_and_counted():
    """The other flat line, and the one that is a gap.

    With no prior close, a holding has no value until its first bar -- so those minutes are
    withheld rather than drawn at zero or at the first price. Drawing them at the first
    price would back-date a figure nobody observed; drawing zero would read as a crash.
    """
    result = series(
        prior_closes={},
        minute_closes={1: {at(14, 0): Decimal("110")}},
    )
    assert result.withheld_minutes == 840  # 00:00 through 13:59
    assert len(result.points) == 1440 - 840
    assert result.points[0].at == at(14, 0)
    # Named, so a caller can say which holding is responsible rather than only how many
    # minutes went missing.
    assert result.incomplete == ("AAPL",)


def test_a_transaction_inside_the_session_makes_it_unstatable():
    """`txn` has a trade date and no time, so the quantity during the session is unknown.

    This is the branch that would otherwise never fire: the demo ledger's newest trade is
    2026-07-02 and `1D` targets a recent session, so only a test that *makes* this state
    exercises it. Folding as of the day's end would show the purchase from midnight and
    folding as of the day before would hide it -- both inventions, so neither is chosen.
    """
    with pytest.raises(IntradaySessionUnstatable) as caught:
        series(
            txns_by_account={
                1: [buy(1, "2026-07-01", "10", "100"), buy(1, "2026-08-17", "5", "300")]
            }
        )
    assert "2026-08-17" in str(caught.value)
    assert "no time of day" in str(caught.value)


def test_a_transaction_the_day_before_or_after_is_fine():
    """The boring half. Without it, refusing every session would pass the test above."""
    for day in ("2026-08-16", "2026-08-18"):
        result = series(txns_by_account={1: [buy(1, day, "10", "100")]})
        # The 08-18 purchase is not held during the 08-17 session at all, so that portfolio
        # is empty and every minute is a stated zero rather than a refusal.
        assert len(result.points) == 1440, day


def test_a_closed_position_cannot_withhold_a_minute():
    """Zero quantity needs no price, the same rule the daily series learned.

    The naive implementation asks for a price anyway and deletes the whole session for a
    portfolio that has ever sold something to zero.
    """
    txns = [
        buy(1, "2026-07-01", "10", "100"),
        Txn(
            instrument_id=1,
            kind="sell",
            trade_date=date(2026, 7, 5),
            quantity=Decimal("-10"),
            price=Decimal("120"),
            fee=Decimal(0),
            currency="USD",
        ),
        buy(2, "2026-07-01", "1", "60000"),
    ]
    result = series(
        txns_by_account={1: txns},
        prior_closes={2: Decimal("64000")},
        minute_closes={},
    )
    assert result.withheld_minutes == 0
    assert result.incomplete == ()
    assert result.points[0].unrealized == Decimal("4000")


def test_a_foreign_holding_is_held_at_the_sessions_one_rate():
    """`fx_rate` publishes daily, so there is no intraday rate to apply.

    Stated rather than smoothed over: the line moves with the price and not with the
    currency. The daily series converts each day at that day's rate, which is the same rule
    at the resolution the data actually has.
    """
    result = series(
        txns_by_account={1: [buy(3, "2026-07-01", "1", "50000", currency="EUR")]},
        prior_closes={3: Decimal("52000")},
        rates={"EUR": Decimal("1.1")},
        minute_closes={3: {at(12, 0): Decimal("53000")}},
    )
    by_minute = {p.at: p.unrealized for p in result.points}
    # (52000 - 50000) * 1.1, then (53000 - 50000) * 1.1
    assert by_minute[at(0, 0)] == Decimal("2200.0")
    assert by_minute[at(12, 0)] == Decimal("3300.0")


def test_a_foreign_holding_with_no_rate_withholds_every_minute():
    """The refusal `valuation` already makes, at this resolution: never convert at 1.0."""
    result = series(
        txns_by_account={1: [buy(3, "2026-07-01", "1", "50000", currency="EUR")]},
        prior_closes={3: Decimal("52000")},
        rates={},
    )
    assert result.points == ()
    assert result.withheld_minutes == 1440
    assert result.incomplete == ("BTCEUR",)


def test_the_fold_runs_per_account_then_sums():
    """Unit 13's rule, at this resolution too.

    Average cost belongs to the account holding the shares, so two accounts holding the same
    instrument are folded apart and added -- not concatenated into one running position.
    """
    result = series(
        txns_by_account={
            1: [buy(2, "2026-07-01", "1", "60000")],
            2: [buy(2, "2026-07-02", "1", "70000")],
        },
        prior_closes={2: Decimal("65000")},
        minute_closes={},
    )
    # 2 * 65000 - (60000 + 70000) = 0
    assert result.points[0].market_value == Decimal("130000")
    assert result.points[0].cost_basis == Decimal("130000")
    assert result.points[0].unrealized == Decimal(0)


def test_the_session_is_echoed_so_a_caller_can_name_the_day_it_drew():
    assert series().session == SESSION
