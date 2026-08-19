"""Binance daily klines, keyless, for crypto history.

Same host family as the websocket feed and for the same reason: the market-data
domain answers from jurisdictions where api.binance.com returns 451. Decoding is
pure and lives in decode_klines; fetch_daily_bars only pages.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.providers.base import (
    RAW,
    MalformedFrameError,
    ProviderBar,
    ProviderMinuteBar,
    ProviderPagingError,
    bars_field,
    decimal_field,
    epoch_millis,
    get_json,
)

NAME = "binance_rest"
KLINES_URL = "https://data-api.binance.vision/api/v3/klines"

# The endpoint's own maximum rows per call.
PAGE_LIMIT = 1000
# A bound, not a budget: 1000 daily bars a page means five pages already reach
# further back than the exchange exists. An unbounded loop inside a job holding
# a transaction is the failure this prevents.
MAX_PAGES = 8
# One UTC day of minutes is 1,440 rows against a 1,000-row page, so two pages is the
# real cost and the bound is deliberately not much larger: this is a backfill loop
# over ten instruments and a runaway here is ten runaways.
MINUTE_MAX_PAGES = 4

DAY_MS = 86_400_000
MINUTE_MS = 60_000

DAILY_INTERVAL = "1d"
MINUTE_INTERVAL = "1m"

# A kline is a positional array. The fields after close time are quote volume
# and taker breakdowns, which nothing here stores.
_OPEN_TIME = 0
_OPEN = 1
_HIGH = 2
_LOW = 3
_CLOSE = 4
_VOLUME = 5
_CLOSE_TIME = 6
_TRADES = 8
_MIN_FIELDS = 7
# A minute decoder reads field 8, so it needs a longer row than the daily one.
_MIN_FIELDS_MINUTE = 9


def kline_params(
    symbol: str, start_ms: int, end_ms: int, *, interval: str = DAILY_INTERVAL
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "interval": interval,
        "startTime": start_ms,
        "endTime": end_ms,
        "limit": PAGE_LIMIT,
    }


def decode_klines(symbol: str, payload: Any) -> list[ProviderBar]:
    """One klines response -> bars, in the order the provider sent them.

    `adjust_kind` is always 'raw'. Crypto has no corporate actions, but a
    back-adjusted series is a whole-series rewrite whoever writes 'back' owns,
    so this decoder claims only what it observed.
    """
    if not isinstance(payload, list):
        raise MalformedFrameError(
            f"{NAME}: expected a list of klines, got {type(payload).__name__}"
        )

    bars = []
    for row in payload:
        if not isinstance(row, list) or len(row) < _MIN_FIELDS:
            raise MalformedFrameError(f"{NAME}: kline is not an array of at least {_MIN_FIELDS}")
        opened = epoch_millis(NAME, "openTime", bars_field(NAME, row, _OPEN_TIME))
        bars.append(
            ProviderBar(
                provider_symbol=symbol,
                # The interval is UTC-aligned, so the open time's date is the
                # bar's date with no session logic involved.
                bar_date=opened.date(),
                open=decimal_field(NAME, "open", bars_field(NAME, row, _OPEN)),
                high=decimal_field(NAME, "high", bars_field(NAME, row, _HIGH)),
                low=decimal_field(NAME, "low", bars_field(NAME, row, _LOW)),
                close=decimal_field(NAME, "close", bars_field(NAME, row, _CLOSE)),
                volume=decimal_field(NAME, "volume", bars_field(NAME, row, _VOLUME)),
                as_of=epoch_millis(NAME, "closeTime", bars_field(NAME, row, _CLOSE_TIME)),
                adjust_kind=RAW,
            )
        )
    return bars


def closed_only(bars: Sequence[ProviderBar], through: date) -> list[ProviderBar]:
    """Drop anything past `through`, which is how the in-progress candle goes.

    Today's kline exists from the first second of the day: its close is the
    current price and its high, low and volume are incomplete. The caller asks
    for yesterday, and this makes that a property of the data rather than a
    property of the request.
    """
    return [bar for bar in bars if bar.bar_date <= through]


async def fetch_daily_bars(
    client: Any, symbol: str, start: date, end: date, *, max_pages: int = MAX_PAGES
) -> list[ProviderBar]:
    """Every daily bar from `start` to `end` inclusive, paging on startTime."""
    if end < start:
        raise ValueError(f"{NAME}: end {end} is before start {start}")

    cursor = _midnight_ms(start)
    end_ms = _midnight_ms(end)
    bars: list[ProviderBar] = []
    pages = 0

    while cursor <= end_ms:
        pages += 1
        if pages > max_pages:
            raise ProviderPagingError(f"{NAME}: {symbol} took more than {max_pages} pages")

        params = kline_params(symbol, cursor, end_ms)
        page = decode_klines(symbol, await get_json(client, NAME, KLINES_URL, params))
        if not page:
            break
        bars.extend(page)

        # The second guard. A server repeating a window, or arithmetic that
        # fails to advance, is an infinite loop that max_pages would only bound
        # after eight wasted calls.
        nxt = _midnight_ms(page[-1].bar_date) + DAY_MS
        if nxt <= cursor:
            raise ProviderPagingError(f"{NAME}: window did not advance past {page[-1].bar_date}")
        cursor = nxt

    return [bar for bar in closed_only(bars, end) if bar.bar_date >= start]


def decode_minute_klines(symbol: str, payload: Any) -> list[ProviderMinuteBar]:
    """One `1m` klines response -> minute bars, in the order the provider sent them.

    A separate decoder rather than a mode of `decode_klines`, because the two return
    different types for a reason: a daily bar carries a date plus a separately stated
    `as_of`, and a minute bar's key is the instant itself. Sharing one function would
    mean a branch on which fields to fill, and the daily path has no `trades`.
    """
    if not isinstance(payload, list):
        raise MalformedFrameError(
            f"{NAME}: expected a list of klines, got {type(payload).__name__}"
        )

    bars = []
    for row in payload:
        if not isinstance(row, list) or len(row) < _MIN_FIELDS_MINUTE:
            raise MalformedFrameError(
                f"{NAME}: minute kline is not an array of at least {_MIN_FIELDS_MINUTE}"
            )
        opened = epoch_millis(NAME, "openTime", bars_field(NAME, row, _OPEN_TIME))
        trades = bars_field(NAME, row, _TRADES)
        if not isinstance(trades, int):
            raise MalformedFrameError(f"{NAME}: numberOfTrades={trades!r} is not an int")
        if opened.second or opened.microsecond:
            raise MalformedFrameError(
                f"{NAME}: minute kline opened at {opened.isoformat()}, not on a minute"
            )
        bars.append(
            ProviderMinuteBar(
                provider_symbol=symbol,
                # The interval is UTC-aligned, so the open time *is* the bucket and no
                # rounding is needed. An unaligned open time would violate minute_bar's
                # primary key rather than merely look odd, so it is checked above rather
                # than trusted.
                bucket=opened,
                open=decimal_field(NAME, "open", bars_field(NAME, row, _OPEN)),
                high=decimal_field(NAME, "high", bars_field(NAME, row, _HIGH)),
                low=decimal_field(NAME, "low", bars_field(NAME, row, _LOW)),
                close=decimal_field(NAME, "close", bars_field(NAME, row, _CLOSE)),
                volume=decimal_field(NAME, "volume", bars_field(NAME, row, _VOLUME)),
                trades=trades,
            )
        )
    return bars


async def fetch_minute_bars(
    client: Any,
    symbol: str,
    start: datetime,
    end: datetime,
    *,
    max_pages: int = MINUTE_MAX_PAGES,
) -> list[ProviderMinuteBar]:
    """Every minute bar in `[start, end)`, paging on startTime.

    `end` is **exclusive**, unlike `fetch_daily_bars`, because a caller here means one
    UTC day and writing that as an inclusive `23:59` end invites an off-by-one minute
    that nothing would notice: 1,439 points look exactly like 1,440.

    A full day is 1,440 minutes against a 1,000-row page, so unlike the daily path this
    one **always** pages, and the final page is short. That is the case the daily
    fetcher never exercised: it terminates on `cursor > end_ms`, and a short last page
    has to leave the loop by that route rather than by being empty.
    """
    if end <= start:
        raise ValueError(f"{NAME}: end {end.isoformat()} is not after {start.isoformat()}")

    cursor = int(start.timestamp() * 1000)
    # Inclusive for the provider, which treats endTime as inclusive.
    end_ms = int(end.timestamp() * 1000) - MINUTE_MS
    bars: list[ProviderMinuteBar] = []
    pages = 0

    while cursor <= end_ms:
        pages += 1
        if pages > max_pages:
            raise ProviderPagingError(f"{NAME}: {symbol} took more than {max_pages} pages")

        params = kline_params(symbol, cursor, end_ms, interval=MINUTE_INTERVAL)
        page = decode_minute_klines(
            symbol, await get_json(client, NAME, KLINES_URL, params)
        )
        if not page:
            break
        bars.extend(page)

        nxt = int(page[-1].bucket.timestamp() * 1000) + MINUTE_MS
        if nxt <= cursor:
            raise ProviderPagingError(
                f"{NAME}: window did not advance past {page[-1].bucket.isoformat()}"
            )
        cursor = nxt

    return bars


def _midnight_ms(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)


def days_back(through: date, years: int) -> date:
    """The start date for a backfill of `years` years ending at `through`."""
    return through - timedelta(days=round(365.25 * years))
