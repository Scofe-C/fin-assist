"""`GET /v1/positions` over HTTP, against the running stack.

What this tier adds over `tests/contract/test_portfolio.py` is the two boundaries a
contract test calls through rather than across: the ASGI response validation, which
**drops** any key the declared `PortfolioOut` does not name, and the JSON encoder,
which is where a `Decimal` that escaped `serialize` would turn into a float. Both are
silent, and both are invisible to a test that inspects the DTO in process.

## Shape, never values

Nothing here asserts a price, a total or a symbol. The portfolio belongs to the seeded
demo user, whose ledger a developer may have added to and whose prices depend on
whether the streamer has been running -- and Unit 8 already paid for the lesson that a
test depending on state another process writes is a test that fails for reasons
unrelated to what it checks.

## An empty ledger skips rather than passes

Without `seed_demo_portfolio.py` the response is a valid portfolio with no rows, and
every per-row assertion below would be vacuous while the run went green. A check that
did not check must not print PASS -- the same rule `check_all.py` follows for its two
skips.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app.api.deps import TOKEN_HEADER
from app.domain.staleness import DISPLAY_FRESHNESS
from app.domain.types import PRICE_SOURCES
from app.services.market import DataQualityOut
from app.services.portfolio import PortfolioOut, PositionRowOut
from app.settings import get_settings

# Synchronous, unlike the rest of this tier: a read has nothing to wait for and no
# second process to coordinate with, so an event loop would be scaffolding around one
# request.
pytestmark = [pytest.mark.e2e]

API_BASE = "http://localhost:8000"

# Every field that carries an amount, a quantity or a ratio. All of them are strings
# on the wire or null, and the two that may not be null are named separately because
# "never null" is the claim the ledger half of the DTO makes.
MONEY_FIELDS = (
    "quantity",
    "avg_cost",
    "cost_basis",
    "realized_pnl",
    "total_fees",
    "price",
    "market_value",
    "unrealized",
    "unrealized_pct",
    "weight",
)
ALWAYS_PRESENT = ("quantity", "avg_cost", "cost_basis", "realized_pnl", "total_fees")
# `coverage_by_cost` is deliberately not here. It is null when a holding's cost basis
# cannot be stated in the base currency -- which the demo ledger's EUR position
# produces until `daily_fx` has run once -- and pinning it non-null would fail on a
# fresh clone for a correct answer.
NEVER_NULL_TOTALS = ("total_cost", "total_realized", "total_fees")


@pytest.fixture
def api() -> Iterator[httpx.Client]:
    token = get_settings().internal_api_token
    if not token:
        pytest.skip("e2e needs INTERNAL_API_TOKEN configured, the same value the API has")
    with httpx.Client(base_url=API_BASE, headers={TOKEN_HEADER: token}, timeout=10) as client:
        yield client


@pytest.fixture
def portfolio(api: httpx.Client) -> PortfolioOut:
    try:
        response = api.get("/v1/positions")
    except httpx.HTTPError as exc:
        pytest.skip(f"e2e needs web-api at {API_BASE}: {exc}")
    if response.status_code == 401:  # pragma: no cover - a misconfigured token
        pytest.skip("the API refused our INTERNAL_API_TOKEN; the two values differ")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    body: Any = response.json()
    if not body["positions"]:
        pytest.skip(
            "the demo ledger is empty, so every row assertion here would be vacuous: "
            "run `uv run python scripts/seed_demo_portfolio.py` first"
        )
    return body


def test_the_response_carries_every_declared_key_and_no_other(portfolio: PortfolioOut):
    """The half of the contract that fails quietly.

    FastAPI validates the response against `PortfolioOut` and silently drops keys it
    does not know, so a field added to `as_json()` without being declared simply stops
    arriving -- 200, no error, no field. `tests/unit/test_portfolio_wire.py` asserts the
    two agree; this asserts the wire actually carries what they agreed on.
    """
    assert set(portfolio) == set(PortfolioOut.__annotations__)
    assert set(portfolio["data_quality"]) == set(DataQualityOut.__annotations__)
    for row in portfolio["positions"]:
        assert set(row) == set(PositionRowOut.__annotations__)


def test_every_number_is_a_string_and_absence_is_null(portfolio: PortfolioOut):
    """No float ever reaches the wire, and null never becomes 0.

    A `Decimal` that missed `serialize` would be JSON-encoded as a float here and
    nowhere else -- the DTO holds strings, so only an encoder can produce the failure
    this asserts against.
    """
    for field in NEVER_NULL_TOTALS:
        assert isinstance(portfolio[field], str), f"{field} is {type(portfolio[field])}"
    for field in ("total_value", "total_unrealized", "coverage_by_cost"):
        assert portfolio[field] is None or isinstance(portfolio[field], str)

    for row in portfolio["positions"]:
        for field in MONEY_FIELDS:
            value = row[field]
            assert value is None or isinstance(value, str), f"{row['symbol']}.{field}"
        for field in ALWAYS_PRESENT:
            assert isinstance(row[field], str), (
                f"{row['symbol']}.{field} is null; the ledger answers this field "
                "without a market, so it can always be computed"
            )


def test_an_unvalued_row_nulls_all_four_derived_fields_together(portfolio: PortfolioOut):
    """The invariant the board's `colSpan` depends on.

    The page swallows price, market value, unrealized and weight in one cell on the
    strength of them being absent together. If the backend ever sent a market value
    with no price, or a weight with no market value, the table would render a figure
    in a row it had already declared unavailable.
    """
    for row in portfolio["positions"]:
        if row["market_value"] is not None:
            continue
        assert row["unrealized"] is None, row["symbol"]
        assert row["unrealized_pct"] is None, row["symbol"]
        assert row["weight"] is None, row["symbol"]
        assert row["unavailable_reason"], (
            f"{row['symbol']} could not be valued and gave no reason; the third "
            "display tier has nothing to show the reader"
        )


def test_freshness_is_one_of_the_four_display_states(portfolio: PortfolioOut):
    """The page branches on this string, so an unknown value would fall through to
    the normal rendering -- the failing-open direction.

    `price_source` is checked against `PRICE_SOURCES` rather than a literal tuple. The
    tuple here used to be `(None, "live", "last_bar")`, which had been wrong since Unit
    11 added the settled-close tier and could only fail while the market was shut and
    the streamer stopped -- so it passed every time anybody ran it. Same shape as the
    test that could only fail for three hours a day, and the fix is the same: assert
    against the constant that defines the set.
    """
    for row in portfolio["positions"]:
        assert row["freshness"] in DISPLAY_FRESHNESS, row["freshness"]
        assert row["price_source"] is None or row["price_source"] in PRICE_SOURCES, (
            row["price_source"]
        )


def test_the_age_is_present_exactly_when_a_price_is(portfolio: PortfolioOut):
    """`price_age_seconds` is what the As of column renders as "47m old".

    Two directions, because both are wrong in a way the page would show. An age with no
    price would render a duration for a row that has nothing to be old; a price with no
    age sends the cell to its timestamp fallback, which is correct but silently loses
    the reading the column exists for.

    Never negative: clock skew between a provider and us would otherwise print
    "-3s old". `lib/money.ageParts` refuses one, and this says the API should not send
    one either.
    """
    for row in portfolio["positions"]:
        has_price = row["price"] is not None
        age = row["price_age_seconds"]
        assert (age is not None) == has_price, (row["symbol"], age, row["price"])
        if age is not None:
            assert age >= 0, (row["symbol"], age)


def test_the_totals_are_withheld_exactly_when_a_row_is_unvalued(portfolio: PortfolioOut):
    """The rule the KPI panel and the banner both read, checked against live data.

    The frontend asks two different questions -- the banner filters the rows, the KPI
    reads `total_value` -- and it is only safe for them to disagree in wording if they
    cannot disagree in fact.
    """
    unvalued = [r["symbol"] for r in portfolio["positions"] if r["market_value"] is None]

    if unvalued:
        assert portfolio["total_value"] is None, unvalued
        assert portfolio["total_unrealized"] is None, unvalued
        assert all(r["weight"] is None for r in portfolio["positions"])
    else:
        assert portfolio["total_value"] is not None
        assert all(r["weight"] is not None for r in portfolio["positions"])


def test_coverage_is_a_count_string_and_not_a_ratio(portfolio: PortfolioOut):
    """Two names, two meanings, and the frontend compares one of them as a string.

    `data_quality.coverage` is "1/2" and `coverage_by_cost` is a serialized Decimal.
    Merging them would make an unpriced position that is 1% of the money read like one
    that is 70% of it.
    """
    answered, _, requested = portfolio["data_quality"]["coverage"].partition("/")
    assert answered.isdigit() and requested.isdigit()
    assert int(requested) == len(portfolio["positions"])
    if portfolio["coverage_by_cost"] is not None:
        assert "/" not in portfolio["coverage_by_cost"]
