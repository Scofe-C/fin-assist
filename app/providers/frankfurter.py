"""Frankfurter daily FX rates, keyless, one rate per date.

The range form is what fx_rate.rate_date exists for: period P&L converts at the
rate of the period, not today's. Rates come back as JSON numbers, so decoding
goes through load_frame and never httpx's .json().
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.providers.base import (
    MalformedFrameError,
    decimal_field,
    get_json,
)

NAME = "frankfurter"
BASE_URL = "https://api.frankfurter.dev/v1"


@dataclass(frozen=True, slots=True)
class ProviderRate:
    """One rate: `rate` units of `quote` per one unit of `base`, on `rate_date`."""

    base: str
    quote: str
    rate_date: date
    rate: Decimal


def rates_url(start: date, end: date) -> str:
    return f"{BASE_URL}/{start.isoformat()}..{end.isoformat()}"


def rates_params(base: str, quotes: Sequence[str]) -> dict[str, Any]:
    """Always query with the *foreign* currency as `base`.

    store/fx keys its table (base, quote) and valuation asks
    rate(instrument_currency, portfolio_currency), so a EUR instrument in a USD
    portfolio needs a row whose base is EUR. Asking ?base=USD&symbols=EUR
    returns the reciprocal, and storing that fails silently: the lookup misses
    and the row is refused for "no EUR/USD rate", which is indistinguishable
    from having seeded nothing. Nothing here is ever inverted.
    """
    return {"base": base, "symbols": ",".join(quotes)}


def decode_rates(payload: Any) -> list[ProviderRate]:
    """One range response -> rates, sorted by date then quote.

    Weekends and holidays are simply absent -- the provider serves business days
    only -- which is why store/fx.on_date reads "that date, or the most recent
    one before it".
    """
    if not isinstance(payload, dict):
        raise MalformedFrameError(f"{NAME}: expected an object, got {type(payload).__name__}")

    base = payload.get("base")
    if not isinstance(base, str) or not base:
        raise MalformedFrameError(f"{NAME}: no base currency in the response")

    # The provider can quote a multiple ("amount": 100), which would scale every
    # rate. We never ask for one, so an amount that is not 1 means the response
    # is not what this decoder reads.
    amount = payload.get("amount", 1)
    if decimal_field(NAME, "amount", amount) != Decimal(1):
        raise MalformedFrameError(f"{NAME}: rates are quoted per {amount}, not per 1 {base}")

    rows = payload.get("rates")
    if not isinstance(rows, dict):
        raise MalformedFrameError(f"{NAME}: no rates object in the response")

    rates: list[ProviderRate] = []
    for day, quotes in rows.items():
        if not isinstance(quotes, dict):
            raise MalformedFrameError(f"{NAME}: rates for {day!r} is not an object")
        rate_date = _parse_date(day)
        for quote, value in quotes.items():
            rates.append(
                ProviderRate(
                    base=base.upper(),
                    quote=str(quote).upper(),
                    rate_date=rate_date,
                    rate=decimal_field(NAME, f"rates.{day}.{quote}", value),
                )
            )
    return sorted(rates, key=lambda r: (r.rate_date, r.quote))


async def fetch_rates(
    client: Any, base: str, quotes: Sequence[str], start: date, end: date
) -> list[ProviderRate]:
    """Every published rate for one base currency over a date range."""
    if not quotes:
        return []
    if end < start:
        raise ValueError(f"{NAME}: end {end} is before start {start}")
    payload = await get_json(client, NAME, rates_url(start, end), rates_params(base, quotes))
    return decode_rates(payload)


def _parse_date(text: object) -> date:
    try:
        return date.fromisoformat(str(text))
    except ValueError as exc:
        raise MalformedFrameError(f"{NAME}: {text!r} is not a date") from exc
