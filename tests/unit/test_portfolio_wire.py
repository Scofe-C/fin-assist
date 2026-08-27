"""The declared wire shape and the serializer must be the same set of keys.

`test_chat_wire.py` makes the argument in full and it applies unchanged: FastAPI
validates a response against the declared type and **silently drops** keys the type
does not declare, so a missing declaration is a field that quietly stops arriving
while the endpoint keeps returning 200. The reverse -- a declared key the serializer
omits -- is a 500, which is loud and therefore the less dangerous direction.

What is new here is depth. `PositionRowOut` is nested inside `PortfolioOut`, so a
top-level assertion would guard ten keys and leave nineteen unguarded. Both levels
are walked, over a portfolio with one priced row and one unpriced one -- the row that
carries nulls is the one whose keys are easiest to forget.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import get_type_hints

from app.domain import risk_model, staleness
from app.domain.money import serialize
from app.domain.types import InstrumentRef, Position, PricePoint
from app.domain.valuation import FxTable, StalePolicy, value_positions
from app.services.market import DataQuality, DataQualityOut
from app.services.portfolio import (
    InstrumentRisk,
    InstrumentRiskOut,
    MetricOut,
    PortfolioOut,
    PositionRowOut,
    RiskMetricsOut,
    RiskMetricsResult,
    _as_dto,
)

NOW = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)


def held(instrument_id: int, quantity: str) -> Position:
    return Position(
        instrument_id=instrument_id,
        quantity=Decimal(quantity),
        avg_cost=Decimal("100"),
        realized_pnl=Decimal("5"),
        total_fees=Decimal("1"),
        first_acquired=date(2026, 1, 2),
        last_txn_date=date(2026, 6, 1),
    )


def mixed_portfolio() -> PortfolioOut:
    """One priced holding and one with no price at all.

    Built through `value_positions` rather than by hand so the shape under test is
    the shape the endpoint actually returns -- a literal `PortfolioResult` would let
    this test keep passing after valuation changed what it produces.
    """
    positions = {1: held(1, "10"), 2: held(2, "3")}
    instruments = {
        1: InstrumentRef(1, "AAPL", "XNAS", "USD"),
        2: InstrumentRef(2, "BTCUSDT", "CRYPTO", "USD"),
    }
    prices = {1: PricePoint(price=Decimal("190.50"), as_of=NOW, source="live")}
    result = value_positions(
        positions,
        instruments,
        prices,
        FxTable({}),
        "USD",
        NOW,
        StalePolicy.for_display(),
    )
    return _as_dto(result).as_json()


def test_the_portfolio_wire_type_declares_exactly_what_as_json_produces():
    payload = mixed_portfolio()
    assert set(payload) == set(get_type_hints(PortfolioOut))


def test_the_row_wire_type_declares_exactly_what_as_json_produces():
    """Every row, not the first one.

    The two rows do not carry the same information -- one has a price and a market
    value, the other has nulls and a reason -- and `as_json()` emits a fixed key set
    for both. If it ever stops doing that, the payload becomes a union and the
    frontend's type is wrong for half of it.
    """
    rows = mixed_portfolio()["positions"]
    declared = set(get_type_hints(PositionRowOut))

    assert len(rows) == 2
    for row in rows:
        assert set(row) == declared


def test_data_quality_is_declared_too():
    """The nested envelope, which both this DTO and every tool result share."""
    payload = mixed_portfolio()
    assert set(payload["data_quality"]) == set(get_type_hints(DataQualityOut))


def test_an_unpriced_row_nulls_its_value_fields_and_never_zeroes_them():
    """The invariant the wire shape exists to carry, asserted on the wire.

    `domain/valuation` has its own tests for this. What this one adds is that the
    nulls survive serialization: `_maybe` is one `or 0` away from turning "could not
    be computed" into a confident zero, and it is the sort of edit that looks like
    tidying.
    """
    rows = {row["symbol"]: row for row in mixed_portfolio()["positions"]}
    unpriced = rows["BTCUSDT"]

    assert unpriced["price"] is None
    assert unpriced["market_value"] is None
    assert unpriced["unrealized"] is None
    assert unpriced["weight"] is None
    assert unpriced["freshness"] == staleness.MISSING
    assert unpriced["unavailable_reason"]
    # And the fields the ledger answers are still there, because they never needed
    # a price.
    assert unpriced["quantity"] == "3"
    assert unpriced["cost_basis"] == "300"


def test_a_partly_priced_portfolio_withholds_the_total_and_every_weight():
    """The decision the board is built on, pinned here rather than in the page.

    A partial sum is not offered, in any field. The priced row keeps its own
    `market_value`, so nothing is hidden -- what is refused is a figure that reads as
    "your portfolio is worth this" while a position is missing from it, and the same
    object is a tool result, so such a figure would pass verification inside a false
    sentence.
    """
    payload = mixed_portfolio()

    assert payload["total_value"] is None
    assert payload["total_unrealized"] is None
    # Always computable: these come out of the ledger, not out of a market.
    assert payload["total_cost"] == "1300"
    assert payload["total_realized"] == "10"
    assert payload["data_quality"]["coverage"] == "1/2"
    assert payload["coverage_by_cost"] == "0.769230769230769231"
    assert [row["weight"] for row in payload["positions"]] == [None, None]
    # The priced row still says what it is worth. Nothing about withholding the
    # total removes the per-row figure a reader can add up themselves.
    priced = payload["positions"][0]
    assert priced["symbol"] == "AAPL"
    assert priced["market_value"] == "1905"


def test_a_fully_priced_portfolio_states_a_total_and_weights():
    """The other branch, because a test that only sees the null case would pass
    against a serializer that had lost the ability to state a total at all."""
    positions = {1: held(1, "10")}
    instruments = {1: InstrumentRef(1, "AAPL", "XNAS", "USD")}
    prices = {1: PricePoint(price=Decimal("190.50"), as_of=NOW, source="live")}
    result = value_positions(
        positions, instruments, prices, FxTable({}), "USD", NOW, StalePolicy.for_display()
    )
    payload = _as_dto(result).as_json()

    assert payload["total_value"] == "1905"
    assert payload["positions"][0]["weight"] == "1"
    assert payload["data_quality"]["coverage"] == "1/1"


def test_an_empty_ledger_is_an_empty_portfolio_and_not_a_failure():
    """What a fresh clone renders before `seed_demo_portfolio.py` has ever run.

    This is the first call the board makes, so a division by zero here would be the
    first thing a new deployment saw. `coverage_by_cost` reads 1 for a portfolio with
    no cost basis, which mirrors the `"0/0"` decision on the count side: an empty
    request is fully answered.
    """
    result = value_positions(
        {}, {}, {}, FxTable({}), "USD", NOW, StalePolicy.for_display()
    )
    payload = _as_dto(result).as_json()

    assert payload["positions"] == []
    assert payload["as_of"] is None
    assert payload["coverage_by_cost"] == "1"
    assert payload["data_quality"]["coverage"] == "0/0"
    # Zero, not null: a portfolio with nothing in it really is worth nothing, and
    # this is the one place where zero is the honest answer.
    assert payload["total_value"] == "0"
    assert payload["total_cost"] == "0"


# -- the risk block ----------------------------------------------------------
#
# `RiskMetricsOut` had no drift guard at all, and the reason it was missing is the
# reason it is needed. `docs/technical/dependencies.md#any-endpoints-response-shape` asks for a
# `TypedDict` beside the `as_json()` that produces it *and* a recursing key-set
# test; the TypedDict landed in Unit 23 with the note that no endpoint returns it
# yet, and the test was never written because there was no handler to annotate.
# But the *tool* is a reader, so the shape is already a contract with a consumer --
# Unit 24 added `var_confidence` to it, and nothing would have failed had the field
# been declared and not emitted.


def risk_block() -> dict[str, object]:
    """One instrument and one metric, both carrying the absences.

    The metric is an unavailable one on purpose: `MetricOut` emits a fixed key set for
    a stated figure and a withheld one alike, and the withheld row is the one whose
    keys are easiest to forget, exactly as with the unpriced position above.
    """
    return RiskMetricsResult(
        as_of=date(2026, 8, 18),
        base_currency="USD",
        window_days=250,
        window_start=date(2025, 8, 18),
        common_days=240,
        var_confidence=risk_model.VAR_CONFIDENCE_RATIO,
        unadjusted=("BTCUSDT",),
        data_quality=DataQuality(requested=1, answered=1, stale=(), unresolved=()),
        instruments=(
            InstrumentRisk(
                symbol="AAPL",
                exchange="XNAS",
                adjust_kind="back",
                vol=risk_model.VolEstimate(
                    instrument_id=1,
                    estimator="ewma",
                    sigma_daily=Decimal("0.01065000"),
                    sigma_annual=Decimal("0.16905000"),
                    sigma_unavailable=None,
                    n_obs=240,
                    converged=True,
                    fallback_from=None,
                    garch_unavailable="not_implemented",
                ),
                move=risk_model.Anomaly(
                    instrument_id=1,
                    log_return=Decimal("-0.01200000"),
                    simple_return=Decimal("-0.01192800"),
                    sigma_daily=Decimal("0.01065000"),
                    z_score=Decimal("-1.12676000"),
                    percentile=Decimal("0.13000000"),
                    n_obs=240,
                ),
            ),
        ),
        metrics=(
            risk_model.Metric(
                metric="beta_vs_benchmark",
                value=None,
                unavailable_kind="no_benchmark",
                n_obs=None,
                n_holdings=None,
                window_days=None,
            ),
        ),
    ).as_json()


def test_the_risk_wire_type_declares_exactly_what_as_json_produces():
    assert set(risk_block()) == set(get_type_hints(RiskMetricsOut))


def test_the_nested_risk_types_are_declared_too():
    """Three levels, because a top-level assertion would guard ten keys and leave
    twenty-five unguarded -- the same argument this module's docstring makes about
    `PositionRowOut`."""
    payload = risk_block()

    assert set(payload["data_quality"]) == set(get_type_hints(DataQualityOut))
    for row in payload["instruments"]:
        assert set(row) == set(get_type_hints(InstrumentRiskOut))
    for metric in payload["metrics"]:
        assert set(metric) == set(get_type_hints(MetricOut))


def test_the_confidence_level_of_the_loss_quantiles_is_a_value_and_not_a_name():
    """The defect this field exists for, asserted as the property rather than the
    literal.

    `var95_1d` and `es95_1d` carry the level in their *names*. `numeric_verify`
    harvests leaf values and never key substrings, so before this field the level was
    absent from the result and a model writing the standard "1-day 95%
    value-at-risk" had that 95 reported as fabricated and a correct answer withheld.

    Asserted against `risk_model` rather than against `"0.95"` so that changing the
    quantile changes one constant: a hard-coded string here would let the field and
    the arithmetic disagree, which is worse than the absence it replaced.
    """
    payload = risk_block()

    assert payload["var_confidence"] == serialize(risk_model.VAR_CONFIDENCE_RATIO)
    assert Decimal(payload["var_confidence"]) == Decimal("0.95")
    # A string like every other decimal on this boundary, never a float.
    assert isinstance(payload["var_confidence"], str)
