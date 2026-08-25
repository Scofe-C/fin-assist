"""Alpaca daily bars: US equity history, and the first provider with corporate actions.

The designed equity source since Block 01, unbuilt until a credential existed. Two
things about it are unlike `binance_rest`, and both were measured against the live
endpoint rather than read:

**The free tier serves the consolidated tape for settled days and refuses it for today.**
The first probe of `feed=sip` came back 403 and the message is the part that matters:
"subscription does not permit querying **recent** SIP data". Measured across three
windows -- 2020, a fortnight ending a month ago, and one ending yesterday -- SIP answers
200 for all three, and 403 only for a window reaching into today. So daily history takes
`sip`, because `ingest_poll`'s bar window never reaches into a running session, and
IEX would have
recorded about 2.5% of the volume and a close a few cents off the tape (AAPL on
2026-08-17: 305.59 on 38.4M shares consolidated, 305.655 on IEX alone).

That refusal is left **loud rather than degraded**. A window reaching into today raises
`ProviderAuthError` instead of quietly falling back to IEX: a silent switch would write
two different tapes into one `src` with nothing in the row saying which, and thin-feed
figures wearing the consolidated tape's name is the provenance defect this project has
already paid for once.

**"Reaching into today" was the wrong shape for that rule, and a missing session is what
showed it.** The embargo is not about the calendar day; it is about the clock. `end` is
sent as the last instant of the day asked for, so a nightly run at 00:12 UTC asks for an
`end` twelve minutes in the *past* -- and that is refused too. Measured on 2026-08-25,
one symbol, three windows differing only in `end`:

    end = now - 2 minutes    ->  HTTP 403
    end = now - 20 minutes   ->  200, and it holds the session that was missing
    end = yesterday 23:59:59 ->  200 (the same request the 00:12 job made, hours later)

So the restriction is a rolling window of roughly fifteen minutes, and the original
sentence above only ever described the case that reaches furthest into it.
`SIP_RECENCY_MARGIN` is the consequence: `end` is clamped to `now` minus that margin, so
a request issued near midnight UTC asks for a window the subscription will answer. What
this cost before the clamp was one trading day of every equity, silently -- the poll
raised, `ingest_poll` swallowed the raise into `result.failures`, and the job recorded
`state='done'` with an empty `last_error`.

**It serves two adjustments, and this is the first provider where they differ.**
`adjustment=raw` is the observed OHLC; `adjustment=all` is the series re-adjusted for
splits *and dividends*. AAPL's 4:1 on 2020-08-31 is inside a three-year window, so a
`raw`-only history shows a -75% day to anything computing returns -- which is exactly
what `adjust_kind` exists to prevent, and why `fetch_daily_bars` returns **both series**
from one call. `adjust_kind` is part of `daily_bar`'s primary key, so they coexist.

The caveat that goes with `back` here: `all` includes dividends, so this `back` series is
a total-return series, not a split-only one. That is the right input for returns,
volatility and drawdown -- the readers ARCHITECTURE names for `back` -- and it is not the
same as "the same prices with splits undone". A reader wanting split-only adjustment does
not have it and must not assume this is it.

Crypto stays `raw`-only in `binance_rest`, deliberately: there are no corporate actions,
so a `back` row there would claim a re-adjustment nobody performed. The consequence is
that a `back` reader sees equities only, and whoever writes the first `back` consumer has
to decide between duplicating crypto rows and falling back to `raw` for instruments that
have no corporate actions. Recorded rather than guessed at.

Decoding is pure and lives in `decode_bars`; `fetch_daily_bars` pages and nothing else.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.providers.base import (
    BACK,
    RAW,
    MalformedFrameError,
    ProviderBar,
    ProviderMinuteBar,
    ProviderPagingError,
    bars_field,
    decimal_field,
    get_json,
)

NAME = "alpaca"
BARS_URL = "https://data.alpaca.markets/v2/stocks/{symbol}/bars"

# The consolidated tape. Free on this subscription for settled days and 403 for a window
# reaching into today -- see the module docstring. `ingest_poll` asks only as far as
# the venue's last settled session.
FEED = "sip"
# The always-available feed, about 2.5% of volume. Kept as a name because the capture
# script records both, and deliberately **not** used as a fallback.
FEED_IEX = "iex"

# How far back from `now` a `sip` window's `end` has to sit to be answered at all. This is
# a property of the subscription tier, not a choice: the free plan refuses "recent" SIP
# data and the refusal is an HTTP 403, not an empty page. Measured rather than read off a
# pricing page -- 2 minutes is refused, 20 is served -- which puts the real window at
# roughly fifteen and makes this five minutes of headroom.
#
# It matters because `end` is the last instant of the day asked for, so the gap between
# `end` and `now` is smallest exactly when the scheduler is at its most punctual: a
# `daily_bars` run at 00:12 UTC asks for an `end` twelve minutes old and is refused for
# every symbol. Widening the margin is safe (it only ever asks for less recent data);
# narrowing it below the tier's window brings the whole defect back.
SIP_RECENCY_MARGIN = timedelta(minutes=20)

# The provider's own maximum rows per page for this endpoint.
PAGE_LIMIT = 10_000
# A bound rather than a budget, same reasoning as `binance_rest.MAX_PAGES`: an
# unbounded loop inside a job holding a transaction is the failure this prevents.
# 10,000 daily bars a page is forty years, so any real window is one page and this
# only ever catches a provider that keeps handing back a token.
MAX_PAGES = 8

# `adjustment` value -> the `adjust_kind` it produces. Written as a mapping because
# the pairing is the whole point: `all` is a re-adjusted series and `raw` is not, and
# a provider that grew a third adjustment would need a third `adjust_kind` before it
# could be added here.
ADJUSTMENTS: Mapping[str, str] = {"raw": RAW, "all": BACK}

_OPEN = "o"
_HIGH = "h"
_LOW = "l"
_CLOSE = "c"
_VOLUME = "v"
_TIMESTAMP = "t"
_TRADES = "n"

MINUTE_TIMEFRAME = "1Min"
# 1,440 minutes a day against a 10,000-row page, so one session is one page for one
# symbol and the bound only ever catches a provider that keeps handing back a token.
MINUTE_MAX_PAGES = 8


def bar_params(
    start: date,
    end: date,
    adjustment: str,
    page_token: str | None,
    *,
    feed: str = FEED,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The query for one page.

    `end` is sent as the last instant of that day, because the parameter is a timestamp
    and a bare date would be read as its midnight -- which excludes the day asked for.

    It is then **clamped** to `now - SIP_RECENCY_MARGIN`, because that instant is what the
    subscription refuses, not the date. A settled day asked for hours later is unaffected
    -- the clamp only bites when the last instant of `end` is itself recent, which is the
    nightly run's case and nobody else's. `now` is a parameter so the clamp is testable
    without a clock; production passes nothing.

    The precondition is `ingest_poll`'s and is not re-checked here: `end` is a session that
    has already closed. Asking for a *running* day within twenty minutes of midnight UTC
    would clamp `end` below `start`, and no caller does that -- `_fetch_bound` returns the
    last settled session and the backfill script takes the same bound.
    """
    end_ts = datetime.combine(end, datetime.max.time(), tzinfo=UTC)
    ceiling = (now or datetime.now(UTC)) - SIP_RECENCY_MARGIN
    params: dict[str, Any] = {
        "timeframe": "1Day",
        "start": start.isoformat(),
        "end": min(end_ts, ceiling).isoformat().replace("+00:00", "Z"),
        "limit": PAGE_LIMIT,
        "feed": feed,
        "adjustment": adjustment,
    }
    if page_token:
        params["page_token"] = page_token
    return params


def minute_bar_params(
    start: datetime, end: datetime, page_token: str | None, *, feed: str = FEED
) -> dict[str, Any]:
    """The query for one page of minute bars.

    `end` is **exclusive** here, so it is sent one minute short: the parameter is inclusive
    and a caller means one UTC day. The daily variant instead widens `end` to the last
    instant of its day, because there a bare date would be read as midnight and exclude the
    day asked for. Two opposite adjustments for one parameter, which is why neither is
    inlined at a call site.

    Same `feed=sip` decision as the daily path, and the same loud refusal: a window reaching
    into today answers 403 and this module does not fall back to IEX. That matters more here
    than for dailies -- an intraday series drawn from 2.5% of the volume would be visibly,
    plausibly wrong rather than a few cents off.
    """
    params: dict[str, Any] = {
        "timeframe": MINUTE_TIMEFRAME,
        "start": start.isoformat().replace("+00:00", "Z"),
        "end": (end - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "limit": PAGE_LIMIT,
        "feed": feed,
        "adjustment": "raw",
    }
    if page_token:
        params["page_token"] = page_token
    return params


def _bucket(frame: str, value: object) -> datetime:
    """A minute bar's own instant, which is its key.

    Nothing is derived and nothing is invented: unlike `_session_date`, there is no missing
    close time to reason about, because the bar *is* the minute. What this does check is
    that the instant is minute-aligned -- `minute_bar`'s primary key is
    `(instrument_id, bucket)`, so a stray second would store two rows for one minute rather
    than merely look wrong.
    """
    if not isinstance(value, str):
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} is not a timestamp string")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} is not ISO 8601") from exc
    if stamp.tzinfo is None:
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} carries no offset")
    stamp = stamp.astimezone(UTC)
    if stamp.second or stamp.microsecond:
        raise MalformedFrameError(f"{frame}: minute bar at {stamp.isoformat()} is not on a minute")
    return stamp


def decode_minute_bars(
    symbol: str, payload: Any
) -> tuple[list[ProviderMinuteBar], str | None]:
    """One page of minute bars, and the token for the next page.

    A separate decoder from `decode_bars` rather than a mode of it: the two produce
    different types, and this one has no `adjustment` to validate because `minute_bar` has
    no `adjust_kind` column. `n` is the venue's trade count and fills `tick_count`, which is
    NOT NULL -- see `ProviderMinuteBar`.

    **Minute bars are sparse, and that is not an error.** AAPL on 2026-08-17 answers 865
    bars across sixteen hours of extended-hours trading, not 960: a minute in which nothing
    printed has no bar. So a consumer has to carry forward within the session, and absence
    of a bar cannot be read as absence of a price.
    """
    if not isinstance(payload, dict):
        raise MalformedFrameError(f"{NAME}: expected a bars object, got {type(payload).__name__}")

    frame = f"{NAME}:{symbol}:{MINUTE_TIMEFRAME}"
    raw_bars = payload.get("bars")
    if raw_bars is None:
        return [], None
    if not isinstance(raw_bars, list):
        raise MalformedFrameError(f"{frame}: bars is {type(raw_bars).__name__}, not a list")

    bars: list[ProviderMinuteBar] = []
    for row in raw_bars:
        trades = bars_field(frame, row, _TRADES)
        if not isinstance(trades, int):
            raise MalformedFrameError(f"{frame}: {_TRADES}={trades!r} is not an int")
        bars.append(
            ProviderMinuteBar(
                provider_symbol=symbol,
                bucket=_bucket(frame, bars_field(frame, row, _TIMESTAMP)),
                open=decimal_field(frame, _OPEN, bars_field(frame, row, _OPEN)),
                high=decimal_field(frame, _HIGH, bars_field(frame, row, _HIGH)),
                low=decimal_field(frame, _LOW, bars_field(frame, row, _LOW)),
                close=decimal_field(frame, _CLOSE, bars_field(frame, row, _CLOSE)),
                volume=decimal_field(frame, _VOLUME, bars_field(frame, row, _VOLUME)),
                trades=trades,
            )
        )

    token = payload.get("next_page_token")
    if token is not None and not isinstance(token, str):
        raise MalformedFrameError(f"{frame}: next_page_token is {type(token).__name__}")
    return bars, token


async def fetch_minute_bars(
    client: Any,
    symbol: str,
    start: datetime,
    end: datetime,
    *,
    max_pages: int = MINUTE_MAX_PAGES,
) -> list[ProviderMinuteBar]:
    """Every minute bar in `[start, end)` for one symbol, following page tokens."""
    if end <= start:
        raise ValueError(f"{NAME}: end {end.isoformat()} is not after {start.isoformat()}")

    url = BARS_URL.format(symbol=symbol)
    bars: list[ProviderMinuteBar] = []
    token: str | None = None
    pages = 0

    while True:
        pages += 1
        if pages > max_pages:
            raise ProviderPagingError(f"{NAME}: {symbol} took more than {max_pages} pages")
        params = minute_bar_params(start, end, token)
        page, token = decode_minute_bars(symbol, await get_json(client, NAME, url, params))
        bars.extend(page)
        if token is None:
            return bars


def _session_date(frame: str, value: object) -> tuple[date, datetime]:
    """The bar's date and the timestamp the provider gave it.

    Alpaca stamps a daily bar with the **start** of the session -- `04:00:00Z` on a
    summer day, `05:00:00Z` in winter, which is midnight in New York either way. There is
    no close time in the payload, so `as_of` is that instant and **not** a fabricated
    20:00Z: ARCHITECTURE's rule is that a price record carries the `as_of` the provider
    gave, and inventing a close would be our timestamp wearing the provider's clothes.

    Nothing reads it as a tick age. A `daily_close` is judged by
    `staleness.close_within_window`, a **day** rule, precisely because a settled close is
    hours or days old by construction.

    The UTC date of that instant is the session date, since 04:00Z and 05:00Z both fall on
    the same calendar day as the session they open. That is the only place this module
    would otherwise need a trading calendar.
    """
    if not isinstance(value, str):
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} is not a timestamp string")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} is not ISO 8601") from exc
    if stamp.tzinfo is None:
        raise MalformedFrameError(f"{frame}: {_TIMESTAMP}={value!r} carries no offset")
    stamp = stamp.astimezone(UTC)
    return stamp.date(), stamp


def decode_bars(symbol: str, adjustment: str, payload: Any) -> tuple[list[ProviderBar], str | None]:
    """One page -> its bars and the token for the next page, or None when done.

    The single-symbol endpoint answers `{"bars": [...], "next_page_token": ...}`. The
    multi-symbol form nests bars under each symbol instead, and this decoder deliberately
    does not accept it: `BAR_FETCHERS` calls one symbol at a time, so supporting a shape
    no caller can reach would be an untested branch.

    A symbol with no bars in the window answers `{"bars": null}`, which is not an error --
    a holiday week, or an instrument that had not listed yet.
    """
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"{NAME}: unknown adjustment {adjustment!r}")
    if not isinstance(payload, dict):
        raise MalformedFrameError(
            f"{NAME}: expected a bars object, got {type(payload).__name__}"
        )

    frame = f"{NAME}:{symbol}:{adjustment}"
    raw_bars = payload.get("bars")
    if raw_bars is None:
        return [], None
    if not isinstance(raw_bars, list):
        raise MalformedFrameError(f"{frame}: bars is {type(raw_bars).__name__}, not a list")

    adjust_kind = ADJUSTMENTS[adjustment]
    bars: list[ProviderBar] = []
    for row in raw_bars:
        bar_date, as_of = _session_date(frame, bars_field(frame, row, _TIMESTAMP))
        bars.append(
            ProviderBar(
                provider_symbol=symbol,
                bar_date=bar_date,
                open=decimal_field(frame, _OPEN, bars_field(frame, row, _OPEN)),
                high=decimal_field(frame, _HIGH, bars_field(frame, row, _HIGH)),
                low=decimal_field(frame, _LOW, bars_field(frame, row, _LOW)),
                close=decimal_field(frame, _CLOSE, bars_field(frame, row, _CLOSE)),
                volume=decimal_field(frame, _VOLUME, bars_field(frame, row, _VOLUME)),
                as_of=as_of,
                adjust_kind=adjust_kind,
            )
        )

    token = payload.get("next_page_token")
    if token is not None and not isinstance(token, str):
        raise MalformedFrameError(f"{frame}: next_page_token is {type(token).__name__}")
    return bars, token or None


def auth_headers(key_id: str, secret_key: str) -> dict[str, str]:
    """The two headers every request needs.

    A function taking the credential rather than reading `settings`, so this package stays
    settings-free -- the composition root decides which account answers, exactly as
    `stream_sources` does for the Finnhub token.
    """
    return {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret_key}


async def fetch_daily_bars(
    client: Any, symbol: str, start: date, end: date, *, max_pages: int = MAX_PAGES
) -> list[ProviderBar]:
    """Both series for `start`..`end` inclusive: the observed OHLC and the adjusted one.

    Two requests per adjustment window, and the reason they are one function is that they
    have to stay in step. `ingest_poll` resumes from the newest stored `raw` bar, so a run
    that fetched `raw` and not `back` would leave the adjusted series permanently short by
    exactly the days it had already marked as done.
    """
    if end < start:
        raise ValueError(f"{NAME}: end {end} is before start {start}")

    url = BARS_URL.format(symbol=symbol)
    bars: list[ProviderBar] = []
    for adjustment in sorted(ADJUSTMENTS):
        token: str | None = None
        pages = 0
        while True:
            pages += 1
            if pages > max_pages:
                raise ProviderPagingError(
                    f"{NAME}: {symbol} {adjustment} took more than {max_pages} pages"
                )
            params = bar_params(start, end, adjustment, token)
            page, token = decode_bars(
                symbol, adjustment, await get_json(client, NAME, url, params)
            )
            bars.extend(page)
            if token is None:
                break

    # The window is closed on both ends by the request, and asserted here anyway: a bar
    # outside it would silently extend a history whose reach the caller thinks it knows.
    return [bar for bar in bars if start <= bar.bar_date <= end]


def probe_window(today: date, *, days: int = 5) -> tuple[date, date]:
    """A small recent window, for the fixture capture script."""
    return today - timedelta(days=days), today
