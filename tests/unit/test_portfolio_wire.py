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

from app.domain import staleness
from app.domain.types import InstrumentRef, Position, PricePoint
from app.domain.valuation import FxTable, StalePolicy, value_positions
from app.services.market import DataQualityOut
from app.services.portfolio import PortfolioOut, PositionRowOut, _as_dto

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
