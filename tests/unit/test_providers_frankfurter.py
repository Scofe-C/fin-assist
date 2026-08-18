"""Frankfurter decoder, driven by a captured response.

Two things this fixture is here to prove, and neither could be reasoned out:
the rates arrive as JSON numbers rather than strings, and weekends are absent.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.providers import frankfurter
from app.providers.base import MalformedFrameError
from tests.provider_fixtures import load_rest

RECORDING = load_rest("frankfurter", "rates_eur_usd")


def decoded() -> list[frankfurter.ProviderRate]:
    return frankfurter.decode_rates(RECORDING.payload)


def test_the_fixture_is_captured_not_hand_written():
    assert RECORDING.status == 200
    assert RECORDING.header["captured_at"]
    assert RECORDING.header["params"]["base"] == "EUR"


def test_the_direction_is_the_one_valuation_asks_for():
    """The mistake this guards is silent, not loud.

    store/fx keys (base, quote) and valuation asks
    rate(instrument_currency, portfolio_currency), so a EUR holding in a USD
    portfolio needs base=EUR. Storing the reciprocal makes the lookup miss, and
    a miss is refused for "no EUR/USD rate" -- identical to having seeded
    nothing at all.
    """
    assert frankfurter.rates_params("EUR", ["USD"])["base"] == "EUR"
    for rate in decoded():
        assert (rate.base, rate.quote) == ("EUR", "USD")


def test_no_rate_is_ever_a_float():
    """This provider is the one that would have shipped the .json() defect: it
    quotes rates as JSON numbers, so `.json()` yields IEEE doubles and no
    `float(` call exists for the AST gate to see."""
    rates = decoded()
    assert rates
    for rate in rates:
        assert isinstance(rate.rate, Decimal)
        # The literal is preserved rather than rounded through a binary float.
        assert Decimal("0.5") < rate.rate < Decimal("3")


def test_business_days_only_which_is_why_on_date_reads_backwards():
    rates = decoded()
    span = (rates[-1].rate_date - rates[0].rate_date).days + 1
    assert len(rates) < span, "a range with no weekend in it cannot prove the gap"
    assert all(rate.rate_date.weekday() < 5 for rate in rates)


def test_rates_come_back_sorted():
    dates = [rate.rate_date for rate in decoded()]
    assert dates == sorted(dates)


def test_a_scaled_response_is_refused_rather_than_stored():
    """`amount` is 1 in every call we make. If it ever is not, every rate in the
    body is multiplied by it and storing them would be wrong by that factor."""
    payload = {"amount": Decimal("100"), "base": "EUR", "rates": {"2026-08-14": {"USD": 115.67}}}
    with pytest.raises(MalformedFrameError, match="per 100"):
        frankfurter.decode_rates(payload)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"base": "EUR"},
        {"base": "", "rates": {}},
        {"base": "EUR", "rates": {"not-a-date": {"USD": 1}}},
        {"base": "EUR", "rates": {"2026-08-14": "1.15"}},
        {"base": "EUR", "rates": {"2026-08-14": {"USD": "abc"}}},
    ],
)
def test_a_malformed_payload_raises(payload):
    with pytest.raises(MalformedFrameError):
        frankfurter.decode_rates(payload)


def test_the_range_url_carries_both_ends():
    url = frankfurter.rates_url(date(2026, 8, 10), date(2026, 8, 14))
    assert url.endswith("/2026-08-10..2026-08-14")


@pytest.mark.asyncio
async def test_no_currencies_makes_no_call():
    class Refuse:
        async def get(self, *_args, **_kwargs):
            raise AssertionError("asked for rates with no currencies")

    empty = await frankfurter.fetch_rates(Refuse(), "EUR", [], date(2026, 8, 10), date(2026, 8, 14))
    assert empty == []
