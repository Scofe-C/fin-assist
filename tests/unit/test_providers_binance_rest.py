"""Binance klines decoder and pager, driven by a captured response.

The fixture is the contract: it was recorded with a window ending *now*, so its
last candle is in progress. Everything here is pure except the pager, which runs
against a stub client.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.providers import binance_rest
from app.providers.base import MalformedFrameError, ProviderPagingError
from tests.provider_fixtures import load_rest

RECORDING = load_rest("binance_rest", "klines_btcusdt")
REJECTED = load_rest("binance_rest", "klines_invalid_symbol")


def decoded() -> list:
    return binance_rest.decode_klines("BTCUSDT", RECORDING.payload)


def test_the_fixture_is_captured_not_hand_written():
    assert RECORDING.status == 200
    assert RECORDING.header["captured_at"]
    assert "binance.vision" in RECORDING.header["url"]


def test_every_captured_kline_decodes_in_order():
    bars = decoded()
    assert len(bars) >= 2
    dates = [bar.bar_date for bar in bars]
    assert dates == sorted(dates)
    assert len(set(dates)) == len(dates), "one bar per day"
    for bar in bars:
        assert bar.provider_symbol == "BTCUSDT"
        assert bar.low <= bar.open <= bar.high
        assert bar.low <= bar.close <= bar.high
        # The provider's own close time, which is the instant the bar covers up
        # to -- not when we fetched it.
        assert bar.as_of.date() == bar.bar_date
        assert bar.as_of.hour == 23


def test_no_price_is_ever_a_float():
    """The .json() defect, asserted rather than trusted.

    httpx's .json() would hand this decoder floats and no `float(` call would
    appear for the AST gate to catch. Binance quotes its prices as strings, so
    this file could never fail that way -- which is exactly why the assertion
    goes in beside the provider that cannot catch it.
    """
    for bar in decoded():
        for value in (bar.open, bar.high, bar.low, bar.close, bar.volume):
            assert isinstance(value, Decimal), f"{value!r} is {type(value).__name__}"


def test_the_fixture_holds_an_in_progress_candle_and_closed_only_drops_it():
    """The partial candle is the one dated the day of capture.

    Read off the header rather than off datetime.now(), or this test starts
    failing the day after the fixture was recorded -- a clock in an assertion
    about a file that cannot change.
    """
    bars = decoded()
    captured_day = datetime.fromisoformat(RECORDING.header["captured_at"]).date()
    assert bars[-1].bar_date == captured_day, "the capture did not include today"

    closed = binance_rest.closed_only(bars, captured_day - timedelta(days=1))
    assert len(closed) == len(bars) - 1
    assert all(bar.bar_date < captured_day for bar in closed)


def test_an_unknown_symbol_is_an_error_and_not_an_empty_list():
    """A typo must not read as an instrument with no history."""
    assert REJECTED.status == 400
    assert isinstance(REJECTED.payload, dict)
    assert "symbol" in str(REJECTED.payload.get("msg", "")).lower()


@pytest.mark.parametrize(
    "payload",
    [
        {"klines": []},
        [{"openTime": 1}],
        [[1755043200000, "1", "2"]],
        [[None, "1", "2", "3", "4", "5", 1755129599999]],
        [[1755043200000, "1", "2", "3", "not a number", "5", 1755129599999]],
        [[1755043200000, "1", "2", "3", "4", "5", "not a timestamp"]],
    ],
)
def test_a_malformed_payload_raises_rather_than_returning_less(payload):
    with pytest.raises(MalformedFrameError):
        binance_rest.decode_klines("BTCUSDT", payload)


def test_kline_params_ask_for_daily_bars_within_the_window():
    params = binance_rest.kline_params("BTCUSDT", 1, 2)
    assert params["interval"] == "1d"
    assert params["limit"] == binance_rest.PAGE_LIMIT
    assert (params["startTime"], params["endTime"]) == (1, 2)


class StubClient:
    """A client whose pages are decided by the test, not by a server."""

    def __init__(self, pages: list[list[list[Any]]]) -> None:
        self.pages = pages
        self.calls: list[dict[str, Any]] = []

    async def get(self, url: str, params: dict[str, Any]) -> Any:
        self.calls.append(params)
        page = self.pages[min(len(self.calls) - 1, len(self.pages) - 1)]
        return StubResponse(page)


class StubResponse:
    status_code = 200

    def __init__(self, page: list[list[Any]]) -> None:
        import json

        self.text = json.dumps(page)


def kline(day: date, close: str = "100") -> list[Any]:
    opened = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)
    return [opened, "99", "101", "98", close, "1", opened + binance_rest.DAY_MS - 1]


@pytest.mark.asyncio
async def test_paging_walks_forward_and_returns_the_whole_window():
    client = StubClient(
        [
            [kline(date(2026, 8, 10)), kline(date(2026, 8, 11))],
            [kline(date(2026, 8, 12))],
            [],
        ]
    )
    bars = await binance_rest.fetch_daily_bars(
        client, "BTCUSDT", date(2026, 8, 10), date(2026, 8, 12)
    )

    assert [bar.bar_date for bar in bars] == [
        date(2026, 8, 10),
        date(2026, 8, 11),
        date(2026, 8, 12),
    ]
    # The second call must start after the last bar of the first, or the pages
    # overlap and every bar is fetched twice.
    assert client.calls[1]["startTime"] > client.calls[0]["startTime"]


@pytest.mark.asyncio
async def test_a_window_that_does_not_advance_raises():
    """The guard max_pages cannot replace: a server repeating a page is an
    infinite loop, and a bound only stops it after eight wasted calls.

    The shape is a server that ignores startTime and keeps answering with the
    same page: the first call makes progress, the second does not.
    """
    client = StubClient([[kline(date(2026, 8, 10))]])
    with pytest.raises(ProviderPagingError, match="did not advance"):
        await binance_rest.fetch_daily_bars(
            client, "BTCUSDT", date(2026, 8, 10), date(2026, 8, 15)
        )


@pytest.mark.asyncio
async def test_too_many_pages_raises_rather_than_looping():
    days = [date(2026, 1, 1) + timedelta(days=n) for n in range(10)]
    client = StubClient([[kline(day)] for day in days])
    with pytest.raises(ProviderPagingError, match="more than 3 pages"):
        await binance_rest.fetch_daily_bars(
            client, "BTCUSDT", days[0], days[-1], max_pages=3
        )


@pytest.mark.asyncio
async def test_a_backwards_window_is_refused_before_any_call():
    client = StubClient([[]])
    with pytest.raises(ValueError, match="before start"):
        await binance_rest.fetch_daily_bars(client, "BTCUSDT", date(2026, 8, 11), date(2026, 8, 10))
    assert client.calls == []


def test_days_back_covers_the_years_asked_for():
    """At least the whole span, leap years included -- a backfill that asks for
    three years and gets 1095 days is short by a day nobody would notice."""
    through = date(2026, 8, 16)
    assert binance_rest.days_back(through, 3) <= through.replace(year=through.year - 3)
