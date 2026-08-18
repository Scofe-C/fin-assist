"""`value_positions`: what it computes, and every way it refuses to.

Most of these are about the refusals, which is the right proportion. Valuing a
priced position in the base currency is two multiplications; the work is in the
five distinct reasons a number may not exist and in keeping each of them
distinguishable from zero and from each other all the way out.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain import staleness
from app.domain.types import DAILY_CLOSE, InstrumentRef, Position, PricePoint
from app.domain.valuation import FxConversion, FxTable, StalePolicy, value_positions

NOW = datetime(2026, 8, 17, 16, 0, tzinfo=UTC)

AAPL = InstrumentRef(1, "AAPL", "XNAS", "USD")
BTC = InstrumentRef(2, "BTCUSDT", "CRYPTO", "USD")
TENCENT = InstrumentRef(3, "0700.HK", "XHKG", "HKD")

NO_RATES = FxTable({})


def position(
    instrument_id: int, quantity: str, avg_cost: str, *, realized: str = "0", fees: str = "0"
) -> Position:
    return Position(
        instrument_id=instrument_id,
        quantity=Decimal(quantity),
        avg_cost=Decimal(avg_cost),
        realized_pnl=Decimal(realized),
        total_fees=Decimal(fees),
        first_acquired=date(2026, 1, 5),
        last_txn_date=date(2026, 6, 5),
    )


def price(value: str, *, age_seconds: int = 0, source: str = "live") -> PricePoint:
    return PricePoint(
        price=Decimal(value), as_of=NOW - timedelta(seconds=age_seconds), source=source
    )


def value(positions, instruments, prices, *, policy=None, fx=NO_RATES, base="USD"):
    return value_positions(
        positions,
        instruments,
        prices,
        fx,
        base,
        NOW,
        policy or StalePolicy.for_display(),
    )


# -- the ordinary case ---------------------------------------------------------


def test_a_priced_position_values_and_reports_its_unrealized_result():
    result = value(
        {1: position(1, "60", "27.525")}, {1: AAPL}, {1: price("30")}
    )
    row = result.rows[0]

    assert row.market_value == Decimal("1800")
    assert row.unrealized == Decimal("148.5")  # 1800 - 1651.5
    # 148.5 / 1651.5, on the eighteen-place scale. About 9%.
    assert row.unrealized_pct == Decimal("0.089918256130790191")
    assert row.freshness == staleness.FRESH
    assert row.price_source == "live"
    assert row.weight == Decimal("1")
    assert result.total_value == Decimal("1800")
    assert result.coverage_by_cost == Decimal("1")


def test_the_ledger_totals_are_never_null_because_they_need_no_market():
    """`total_cost`, `total_realized` and `total_fees` come out of the fold.

    Typing them as optional would teach every consumer to guard against a `None`
    that cannot occur, and that guard is eventually spelled `or 0` -- which is the
    one thing the missing-is-not-zero rule forbids. So they are plain Decimals
    even in the case where nothing at all could be priced.
    """
    result = value({1: position(1, "10", "100", realized="55", fees="3")}, {1: AAPL}, {})

    assert result.total_value is None, "nothing could be priced"
    assert result.total_cost == Decimal("1000")
    assert result.total_realized == Decimal("55")
    assert result.total_fees == Decimal("3")


# -- the five refusals ---------------------------------------------------------


def test_no_price_at_all_is_missing_and_not_zero():
    result = value({1: position(1, "10", "100")}, {1: AAPL}, {})
    row = result.rows[0]

    assert row.market_value is None
    assert row.unrealized is None
    assert row.freshness == staleness.MISSING
    assert row.price is None
    assert "cache is cold" in (row.unavailable_reason or "")
    assert result.excluded == (1,)


def test_a_price_past_an_hour_is_not_presented_as_current():
    """The third display tier, and the one that needs a durable price source.

    Redis would have dropped this key long ago -- the TTL is
    `alert_max_age_seconds * 3`, ninety seconds for crypto -- so this row can only
    exist because `get_quotes` falls back to the last `minute_bar` close. The row
    still carries the price, because "last known 61,251 at 14:52" is a sentence a
    reader can use; what it does not carry is a market value, because that would
    read as current.
    """
    result = value(
        {2: position(2, "0.5", "60000")},
        {2: BTC},
        {2: price("61251.30", age_seconds=7200, source="last_bar")},
    )
    row = result.rows[0]

    assert row.freshness == staleness.UNAVAILABLE
    assert row.price == Decimal("61251.30"), "the last known price is still worth saying"
    assert row.price_source == "last_bar"
    assert row.market_value is None, "but it is not what the position is worth now"
    assert result.total_value is None
    # And the envelope warns, which it did not until the board was built. A price
    # this old reports `stale: []` if the list counts only the STALE state -- a
    # warning field saying nothing is wrong -- while `services/market.Quote.stale`
    # calls the same freshness stale and `get_quotes` lists it. One word, one
    # meaning, across both producers of the field.
    assert result.stale == ("BTCUSDT",)


def test_stale_is_flagged_and_kept_for_display_and_dropped_for_alerting():
    """One arithmetic, two tolerances -- the reason `policy` is a parameter.

    Six minutes is past the crypto display threshold (300s) and far past the
    alert one (30s). Display keeps the number and labels it; alerting refuses it.
    Had the tolerance been a module constant, the second caller would have needed
    a second copy of these sums.
    """
    positions = {2: position(2, "0.5", "60000")}
    prices = {2: price("62000", age_seconds=360)}

    shown = value(positions, {2: BTC}, prices, policy=StalePolicy.for_display())
    alerted = value(positions, {2: BTC}, prices, policy=StalePolicy.for_alerting())

    assert shown.rows[0].market_value == Decimal("31000")
    assert shown.rows[0].freshness == staleness.STALE
    assert shown.stale == ("BTCUSDT",)
    assert shown.total_value == Decimal("31000")

    assert alerted.rows[0].market_value is None
    assert alerted.excluded == (2,)
    assert alerted.total_value is None


def test_a_currency_with_no_rate_is_refused_rather_than_converted_at_one():
    """The case with no live consumer, tested because the failure is invisible.

    Both seeded instruments and the seeded user are USD, so this cannot fire
    today. The alternative to refusing is converting at 1.0, which would value an
    HKD position as though it were dollars -- wrong by roughly a factor of eight,
    in a number with nothing downstream to question it. A test now costs less than
    the discovery later.
    """
    result = value({3: position(3, "100", "300")}, {3: TENCENT}, {3: price("320")})
    row = result.rows[0]

    assert row.price == Decimal("320"), "we know the price"
    assert row.market_value is None, "we cannot state it in USD"
    assert "no HKD/USD rate" in (row.unavailable_reason or "")
    assert result.total_value is None


def test_a_rate_that_exists_is_used():
    result = value(
        {3: position(3, "100", "300")},
        {3: TENCENT},
        {3: price("320")},
        fx=FxTable({("HKD", "USD"): FxConversion(Decimal("0.1275"), date(2026, 8, 17))}),
    )

    assert result.rows[0].market_value == Decimal("4080.0000")  # 100 * 320 * 0.1275
    assert result.total_cost == Decimal("3825.0000")


def test_a_position_for_an_unknown_instrument_says_so_rather_than_vanishing():
    """A referential problem in our own data, not a market one.

    Dropping the row would make the position disappear from a portfolio the
    ledger says the user holds. The reason names the instrument id, because that
    is what someone would go looking for.
    """
    result = value({9: position(9, "10", "100")}, {}, {9: price("120")})
    row = result.rows[0]

    assert row.symbol == "instrument:9"
    assert row.market_value is None
    assert "no row in the instrument table" in (row.unavailable_reason or "")


# -- coverage, weights, and as_of ----------------------------------------------


def test_coverage_by_cost_weights_by_value_not_by_count():
    """Why both coverage figures exist, in the case where they disagree sharply.

    One position of two is unpriced either way, so the count reads 1/2 whichever
    of them it is. But an unpriced 1% of the portfolio and an unpriced 99% are
    different situations, and only the cost-weighted figure can tell them apart.
    """
    positions = {1: position(1, "1", "100"), 2: position(2, "1", "9900")}

    small_gap = value(positions, {1: AAPL, 2: BTC}, {2: price("10000")})
    large_gap = value(positions, {1: AAPL, 2: BTC}, {1: price("110")})

    assert small_gap.valued_count == 1
    assert large_gap.valued_count == 1, "identical by count"
    assert small_gap.coverage_by_cost == Decimal("0.99")
    assert large_gap.coverage_by_cost == Decimal("0.01")


def test_coverage_is_none_when_a_cost_basis_cannot_be_stated_in_the_base_currency():
    """The defect a EUR holding made reachable, and it is the fifth of this shape.

    A position with no rate is unpriced *and* absent from `total_cost`, so
    `valued_cost / total_cost` came out as exactly 1: full coverage, quoted in a
    banner that is naming the position it does not cover. The denominator is short
    by an amount nothing here can state, so the honest answer is that there is no
    ratio -- the same rule `total_value` already follows.
    """
    positions = {1: position(1, "10", "100"), 3: position(3, "5", "300")}
    result = value(positions, {1: AAPL, 3: TENCENT}, {1: price("110"), 3: price("320")})

    assert result.coverage_by_cost is None
    assert result.total_value is None
    assert result.excluded == (3,)
    assert result.total_cost == Decimal("1000"), "the HKD cost is not summed into USD"


def test_coverage_is_stated_once_every_currency_has_a_rate():
    """The other side of the same branch: a rate makes the denominator whole.

    Without this the fix could be `return None` whenever a foreign currency is
    present at all, which would withhold a figure the normal case can state.
    """
    positions = {1: position(1, "10", "100"), 3: position(3, "5", "300")}
    rates = FxTable({("HKD", "USD"): FxConversion(Decimal("0.128"), date(2026, 8, 17))})
    result = value(positions, {1: AAPL, 3: TENCENT}, {1: price("110"), 3: price("320")}, fx=rates)

    assert result.coverage_by_cost == Decimal("1")
    assert result.total_value is not None


def test_a_closed_position_with_no_rate_still_leaves_coverage_statable():
    """Zero is unconvertible in every currency, so nothing is missing from the sum.

    Nulling coverage on any unconvertible row would withhold the figure for a
    portfolio that sold its one foreign holding years ago, where the denominator is
    exactly right.
    """
    positions = {1: position(1, "10", "100"), 3: position(3, "0", "0", realized="40")}
    result = value(positions, {1: AAPL, 3: TENCENT}, {1: price("110")})

    assert result.coverage_by_cost == Decimal("1")
    assert result.total_value == Decimal("1100")


def test_an_empty_portfolio_has_nothing_to_weigh_and_reads_as_complete():
    """Mirrors the `"0/0"` decision on the count side: an empty ask is answered."""
    result = value({}, {}, {})

    assert result.coverage_by_cost == Decimal("1")
    assert result.total_value == Decimal("0")
    assert result.rows == ()


def test_cost_shares_survive_the_unpriced_position_that_withholds_every_weight():
    """The asymmetry that is the whole reason `cost_share` is not a mode of `weight`.

    `page-portfolio.md`: allocation "needs no market at all", and the partial-coverage row
    of its state table says the allocation is **still valid**. So one unpriced holding
    withholds every weight and withholds no share -- and a test asserting only the null half
    would pass with the two fields wired to one condition.
    """
    result = value(
        {1: position(1, "10", "100"), 2: position(2, "1", "1000")},
        {1: AAPL, 2: BTC},
        {1: price("110")},
    )

    assert [row.weight for row in result.rows] == [None, None]
    assert [row.cost_share for row in result.rows] == [Decimal("0.5"), Decimal("0.5")]


def test_cost_shares_sum_to_one():
    result = value(
        {
            1: position(1, "10", "100"),
            2: position(2, "2", "300"),
            3: position(3, "5", "20"),
        },
        {1: AAPL, 2: BTC, 3: InstrumentRef(3, "KO", "XNYS", "USD")},
        {1: price("110"), 2: price("310"), 3: price("21")},
    )

    shares = [row.cost_share for row in result.rows]
    assert None not in shares
    assert sum(shares, Decimal(0)) == Decimal("1")


def test_a_cost_basis_that_cannot_be_converted_withholds_every_share():
    """The same all-or-nothing rule, on the condition that makes `coverage_by_cost` null.

    A share of a denominator that is short by an unstatable amount reads as a share of the
    portfolio. The HKD position is missing from `total_cost` entirely, so the USD row's
    "share" would be a share of a sum that does not include its neighbour.
    """
    result = value(
        {1: position(1, "10", "100"), 3: position(3, "100", "300")},
        {1: AAPL, 3: TENCENT},
        {1: price("110")},
    )

    assert result.coverage_by_cost is None
    assert [row.cost_share for row in result.rows] == [None, None]


def test_a_closed_position_has_a_share_of_zero_and_not_a_withheld_one():
    """Zero and unstatable are different, here as everywhere.

    A sold-out holding contributes nothing to the cost basis, which is a **statable** fact
    -- and it is what keeps `cost_unstated` false for it in the sum, so the two halves have
    to agree or a closed foreign position would withhold the whole allocation.
    """
    result = value(
        {1: position(1, "10", "100"), 3: position(3, "0", "0")},
        {1: AAPL, 3: TENCENT},
        {1: price("110")},
    )

    assert result.coverage_by_cost == Decimal("1")
    assert [row.cost_share for row in result.rows] == [Decimal("1"), Decimal("0")]


def test_a_share_uses_the_converted_cost_and_not_the_raw_basis():
    """The numerator is the value `total_cost` was summed from, in the base currency.

    Dividing `cost_basis` by `total_cost` -- which is what a frontend would do if this field
    did not exist -- divides HKD by USD. Here the HKD position is 40% of the cost by its own
    numbers and 7.1% of it once converted, so the wrong arithmetic is not merely imprecise.
    """
    fx = FxTable({("HKD", "USD"): FxConversion(Decimal("0.128"), date(2026, 8, 14))})
    result = value(
        {1: position(1, "10", "150"), 3: position(3, "100", "10")},
        {1: AAPL, 3: TENCENT},
        {1: price("150"), 3: price("10")},
        fx=fx,
    )

    # 1500 USD and 1000 HKD = 128 USD.
    assert result.total_cost == Decimal("1628.000")
    shares = [row.cost_share for row in result.rows]
    assert shares[1] is not None
    assert round(shares[1], 4) == Decimal("0.0786")
    assert sum(shares, Decimal(0)) == Decimal("1")


def test_an_empty_portfolio_withholds_shares_rather_than_dividing_by_zero():
    result = value({}, {}, {})

    assert result.rows == ()
    assert result.total_cost == Decimal(0)


def test_weights_are_all_none_when_any_position_is_unpriced():
    """Not weighted against the priced subset, and the reason is a sentence.

    Weighting against what could be priced produces "AAPL is 60% of your
    portfolio" while 40% of it is unpriced -- false in a way the reader cannot
    detect from the number. All or nothing.
    """
    result = value(
        {1: position(1, "10", "100"), 2: position(2, "1", "60000")},
        {1: AAPL, 2: BTC},
        {1: price("110")},
    )

    assert [row.weight for row in result.rows] == [None, None]
    assert result.rows[0].market_value == Decimal("1100"), "the row is still valued"


def test_as_of_is_the_oldest_contributing_price_not_the_newest():
    """An answer is exactly as current as its weakest input."""
    result = value(
        {1: position(1, "10", "100"), 2: position(2, "1", "60000")},
        {1: AAPL, 2: BTC},
        {1: price("110", age_seconds=240), 2: price("61000", age_seconds=5)},
    )

    assert result.as_of == NOW - timedelta(seconds=240)


def test_a_closed_position_is_worth_zero_which_is_a_number():
    """Zero quantity times a price is genuinely zero, not unknown.

    This is the one place a zero is the right answer, and it is why `excluded`
    keys off `quantity != 0`: a closed position must not make the portfolio total
    unknowable.
    """
    result = value(
        {1: position(1, "0", "0", realized="200")}, {1: AAPL}, {1: price("110")}
    )

    assert result.rows[0].market_value == Decimal("0")
    assert result.total_value == Decimal("0")
    assert result.total_realized == Decimal("200")
    assert result.excluded == ()


def test_a_closed_position_with_no_price_still_does_not_break_the_total():
    result = value({1: position(1, "0", "0", realized="200")}, {1: AAPL}, {})

    assert result.excluded == (), "nothing is held, so nothing needed pricing"
    assert result.total_value == Decimal("0")


def test_now_must_be_timezone_aware():
    with pytest.raises(ValueError, match="tz-aware"):
        value_positions(
            {}, {}, {}, NO_RATES, "USD", datetime(2026, 8, 17, 16, 0), StalePolicy.for_display()
        )


# -- the fourth pricing tier ----------------------------------------------------
#
# Only two instruments have a live feed, so most of a diverse portfolio prices
# from the last settled daily close. Age in seconds is the wrong axis for one:
# yesterday's close is 24 hours old, and judged on the seconds table every equity
# row would be refused whenever the market is shut.


def close_price(value_: str, *, days_ago: int = 1) -> PricePoint:
    """A daily close, stamped at the end of its own session like a real one."""
    day = (NOW - timedelta(days=days_ago)).date()
    return PricePoint(
        price=Decimal(value_),
        as_of=datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
        source=DAILY_CLOSE,
    )


def test_a_close_prices_the_row_and_the_row_is_greyed_not_withheld():
    """The assertion the whole tier exists for, and the one that fails if the
    refusal branch recomputes from seconds instead of reading the verdict."""
    result = value({1: position(1, "10", "100")}, {1: AAPL}, {1: close_price("190")})
    row = result.rows[0]

    assert row.freshness == staleness.STALE
    assert row.market_value == Decimal("1900")
    assert row.unrealized == Decimal("900")
    assert result.total_value == Decimal("1900")
    assert row.weight == Decimal("1")


def test_the_reason_names_the_session_rather_than_a_number_of_seconds():
    """"86400s old, past the 600s threshold for XNAS" is true and useless: a close
    is not late, it is settled."""
    row = value({1: position(1, "10", "100")}, {1: AAPL}, {1: close_price("190")}).rows[0]

    assert row.unavailable_reason == f"the close of {(NOW - timedelta(days=1)).date()}"
    assert "s old" not in row.unavailable_reason


def test_a_close_is_never_fresh_however_recent():
    """Even a close stamped a second ago is a close. Reading `fresh` would make a
    settled session price indistinguishable from a live tick."""
    minutes_old = PricePoint(price=Decimal("190"), as_of=NOW, source=DAILY_CLOSE)
    row = value({1: position(1, "10", "100")}, {1: AAPL}, {1: minutes_old}).rows[0]

    assert row.freshness == staleness.STALE
    assert row.market_value == Decimal("1900")


def test_a_close_past_the_day_window_is_unavailable_and_still_prints_its_price():
    """The third display tier: no value, but "last known X at T" needs an X."""
    stale_close = close_price("190", days_ago=staleness.CLOSE_MAX_AGE_DAYS + 2)
    row = value({1: position(1, "10", "100")}, {1: AAPL}, {1: stale_close}).rows[0]

    assert row.freshness == staleness.UNAVAILABLE
    assert row.market_value is None
    assert row.price == Decimal("190"), "the page has nothing to print without this"
    assert row.price_as_of is not None
    assert "the close of" in row.unavailable_reason


def test_the_same_close_values_a_portfolio_and_cannot_move_an_alert():
    """The asymmetry `policy` exists for, asserted on one price rather than argued.

    for_display flags and values; for_alerting excludes, so a 24-hour-old close
    can never fire an email. Nothing special-cases the source to get this -- the
    alert table's CRYPTO tolerance is thirty seconds and a close is never fresh.
    """
    point = {2: close_price("64532")}
    holding = {2: position(2, "1", "60000")}
    shown = value(holding, {2: BTC}, point)
    alerted = value(holding, {2: BTC}, point, policy=StalePolicy.for_alerting())

    assert shown.rows[0].market_value == Decimal("64532")
    assert alerted.rows[0].market_value is None
    assert alerted.rows[0].freshness == staleness.STALE
    assert "excludes prices that are not current" in alerted.rows[0].unavailable_reason


def test_a_close_in_a_currency_with_no_rate_is_still_refused_for_the_rate():
    """The tier changes which prices are usable, not whether FX is required. A
    fresh-looking row with no market value is exactly the case rowTier reads
    `market_value === null` for."""
    row = value({3: position(3, "100", "300")}, {3: TENCENT}, {3: close_price("320")}).rows[0]

    assert row.price == Decimal("320")
    assert row.market_value is None
    assert "no HKD/USD rate" in row.unavailable_reason


# --- the age carried out to the wire -----------------------------------------
#
# `price_age_seconds` exists so a page can render "47m old" in its own locale
# instead of parsing it out of `unavailable_reason`, which is prose. The whole
# value of the field is that it is the *same* integer the freshness verdict was
# made from -- otherwise it is a second definition of a price's age, and this
# codebase has paid for that shape four times (`_known_entities` against
# `entity_of`, the two staleness tables, `NO_SEQ` in Python and in Lua, the two
# producers of `data_quality.stale`). These tests pin that, not the formatting.


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (30, staleness.FRESH),
        (700, staleness.STALE),
        (4000, staleness.UNAVAILABLE),
    ],
)
def test_the_age_reported_is_the_age_the_freshness_verdict_was_made_from(age, expected):
    rows = value({1: position(1, "10", "180")}, {1: AAPL}, {1: price("190", age_seconds=age)}).rows
    row = rows[0]

    assert row.price_age_seconds == age
    # The claim that matters: one number, two consumers. If a later refactor
    # recomputed either side from `now - as_of` these could drift and both
    # assertions would still read as reasonable.
    assert row.freshness == expected
    assert staleness.display_freshness(AAPL.exchange, row.price_age_seconds) == row.freshness


def test_a_row_that_never_had_a_price_reports_no_age_rather_than_zero():
    # Missing is not zero, applied to the age itself: 0 would say the price
    # arrived this instant, which is the opposite of what happened.
    rows = value({1: position(1, "10", "180")}, {1: AAPL}, {}).rows

    assert rows[0].price_age_seconds is None
    assert rows[0].freshness == staleness.MISSING


def test_a_priced_row_with_no_rate_still_reports_its_age():
    # The no-FX-rate row is the one unvalued state that keeps a usable price, so
    # it is the one that would look "missing" if the age went out as None. The
    # display tier for it shows the price and its time, both of which exist.
    rows = value(
        {3: position(3, "100", "300")},
        {3: TENCENT},
        {3: price("320", age_seconds=120)},
        fx=NO_RATES,
    ).rows
    row = rows[0]

    assert row.market_value is None
    assert row.price is not None
    assert row.price_age_seconds == 120


def test_a_settled_close_reports_its_real_age_and_is_still_not_fresh():
    # A close is a day old and is deliberately never `fresh`. The age is
    # therefore not what decides this one, and a renderer must key the "age
    # token versus date" choice off `price_source` rather than off the number.
    day = 26 * 3600
    rows = value(
        {2: position(2, "1", "60000")},
        {2: BTC},
        {2: price("61000", age_seconds=day, source=DAILY_CLOSE)},
    ).rows
    row = rows[0]

    assert row.price_age_seconds == day
    assert row.freshness == staleness.STALE
    assert row.market_value is not None


# -- the conversion a row reports is the conversion it used ----------------------

def test_the_reported_fx_rate_is_the_one_the_arithmetic_used():
    """The claim that keeps this from becoming a second derivation.

    A row whose price is in HKD and whose market value is in USD does not reconcile
    on its face, and the rate plus its date are what make it legible. If the wire
    carried a rate looked up separately from the one the multiplication used, the two
    could disagree -- and the row would then explain itself with a number that did not
    produce it. Same rule `price_age_seconds` landed under in Unit 12.
    """
    rate = Decimal("0.1275")
    result = value(
        {3: position(3, "100", "300")},
        {3: TENCENT},
        {3: price("320")},
        fx=FxTable({("HKD", "USD"): FxConversion(rate, date(2026, 8, 17))}),
    )
    row = result.rows[0]

    assert row.fx_rate == rate
    assert row.fx_rate_date == date(2026, 8, 17)
    # Derived from the reported rate rather than from a literal, so this fails if the
    # reported figure is ever anything other than the multiplier.
    assert row.market_value == row.quantity * row.price * row.fx_rate


def test_a_base_currency_position_reports_no_conversion_rather_than_a_rate_of_one():
    """The identity is not a rate anybody published.

    Printing `1.0000` beside a USD holding in a USD portfolio would be noise, and
    worse, it would assert a conversion that did not happen. Both fields are null,
    and `is_identity` is the question rather than `rate == 1` -- a genuine published
    rate of exactly 1.0000 is still a rate.
    """
    result = value({1: position(1, "10", "150")}, {1: AAPL}, {1: price("190")})
    row = result.rows[0]

    assert row.market_value == Decimal("1900")
    assert row.fx_rate is None
    assert row.fx_rate_date is None


def test_a_published_rate_of_exactly_one_is_still_reported():
    """The case that makes `is_identity` necessary rather than tidy. A pegged pair can
    genuinely fix at 1.0000, and testing `rate == 1` would silently reclassify it as
    "no conversion" -- hiding the one fact that explains a row in a foreign currency."""
    pegged = InstrumentRef(9, "PEG", "XHKG", "XXX")
    result = value(
        {9: position(9, "5", "100")},
        {9: pegged},
        {9: price("120")},
        fx=FxTable({("XXX", "USD"): FxConversion(Decimal("1.0000"), date(2026, 8, 18))}),
    )
    row = result.rows[0]

    assert row.market_value == Decimal("600.0000")
    assert row.fx_rate == Decimal("1.0000")
    assert row.fx_rate_date == date(2026, 8, 18)


def test_an_unvalued_row_names_no_conversion():
    """Naming a rate on a row that could not be valued would attach a figure to a
    value that does not exist. Covers the no-rate refusal in particular: the reason
    string says which pair was missing, and the rate fields stay empty."""
    result = value(
        {3: position(3, "100", "300")}, {3: TENCENT}, {3: price("320")}, fx=NO_RATES
    )
    row = result.rows[0]

    assert row.market_value is None
    assert row.fx_rate is None
    assert row.fx_rate_date is None


def test_the_conversion_survives_the_weighting_pass():
    """`_replace_weight` rebuilds the row field by field, and Unit 12 shipped it
    having forgotten `price_age_seconds` -- which raised `TypeError` only because that
    field had no default. These two have no default for the same reason, and this
    asserts the value actually arrives rather than merely that construction succeeds.
    """
    result = value(
        {3: position(3, "100", "300")},
        {3: TENCENT},
        {3: price("320")},
        fx=FxTable({("HKD", "USD"): FxConversion(Decimal("0.1275"), date(2026, 8, 17))}),
    )
    row = result.rows[0]

    assert row.weight is not None, "precondition: this row went through the weighting pass"
    assert row.fx_rate == Decimal("0.1275")
    assert row.fx_rate_date == date(2026, 8, 17)
