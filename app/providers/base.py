"""The QuoteProvider seam, plus the websocket and REST mechanics providers share.

QuoteProvider is the only Protocol here. BarProvider, NewsProvider and
BrokerSyncProvider are named in the design but have no implementation yet, and
`providers/` earns its place as the one abstraction point in this codebase
precisely because there are two real implementations behind it. An interface
with zero implementations is the speculative abstraction this project forbids;
each of the other three arrives with its first real consumer. `ProviderBar` and
the REST helpers below are data shapes and plumbing, not an interface, so they
land with the first bar source rather than waiting for the second.

A provider contributes three things and nothing else: where to connect, what to
say on connect, and how to read a frame. Everything else about a websocket --
the connect, the subscribe, racing recv against shutdown, surviving a bad frame
-- is identical across providers and lives in stream_quotes below. That split is
what keeps `decode` a pure function: it takes a string and returns quotes, so a
captured frame is a complete test input with no I/O anywhere near it.

Providers speak in provider symbols, not instrument ids. Resolving 'BTCUSDT' to
an id is a database question and belongs on the other side of this seam; a
decoder that had to know about it could not be tested with a string.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import partial
from typing import Any, Protocol, runtime_checkable

from app.domain import money
from app.domain.ticks import NO_SEQ
from app.domain.types import BACK, RAW  # noqa: F401  re-exported for the decoders
from app.logging_setup import get_logger

log = get_logger(__name__)


class ProviderAuthError(Exception):
    """The provider refused the handshake over a credential.

    Kept separate from every other connection failure because it is the one
    that does not fix itself. Finnhub does not answer a bad token with an error
    frame -- it refuses the HTTP upgrade with 401, before any frame exists, and
    the observed status is recorded in fixtures/providers/finnhub/. Left
    undistinguished it becomes an ordinary failed connect: the loop backs off
    and redials forever, and the logs say "connection failed" once a minute
    without ever saying that the key is wrong.
    """


class MalformedFrameError(ValueError):
    """A frame could not be decoded. Names the provider and what was wrong.

    Raised by decode, never escaping stream_quotes: one unreadable frame is not
    a reason to drop a connection that is otherwise delivering trades. It is a
    reason to count it, which is why it is an exception rather than a silent
    empty list.
    """


@dataclass(frozen=True, slots=True)
class ProviderQuote:
    """One trade, in the provider's own symbol space.

    Deliberately not a Tick: a Tick carries our instrument_id, and requiring one
    here would drag the alias table into the decoders.
    """

    provider_symbol: str
    price: Decimal
    as_of: datetime
    seq: int = NO_SEQ
    volume: Decimal | None = None


@runtime_checkable
class QuoteProvider(Protocol):
    # Also the value written to Tick.src and matched against
    # instrument_alias.src, so it is a stored value, not a display name.
    name: str

    # Health, not lifecycle: whether silence from this feed is a fault. A
    # session-based feed says False until market_clock exists to say when the
    # market is open -- claiming to check something we cannot check is worse
    # than the gap. Whether to redial after a disconnect is a separate
    # question, answered by TickSource.reconnects.
    expects_continuous_ticks: bool

    def endpoint(self) -> str: ...

    def subscribe_frames(self, symbols: Sequence[str]) -> list[str]:
        """What to send once connected. A list because Finnhub needs one frame
        per symbol while Binance takes them all in one, and because reconnects
        replay exactly this."""
        ...

    def decode(self, raw: str) -> list[ProviderQuote]:
        """One frame -> zero or more quotes. Pure: no I/O, no clock, no state.

        Zero is normal and not an error -- pings, subscription acks and status
        frames all decode to nothing. Raise MalformedFrameError for a frame that
        should have been readable and was not.
        """
        ...


# Injected in tests. Matches websockets.asyncio.client.connect closely enough
# for what stream_quotes does with it.
Connect = Callable[[str], Any]


def decimal_field(frame: str, field: str, value: object) -> Decimal:
    """A JSON scalar -> Decimal, without ever constructing a float.

    Callers parse with `parse_float=Decimal`, which covers every number written
    with a decimal point. Integers do not go through parse_float, so a price
    that happens to land on a round number arrives as an int and would flow on
    as an int -- past Tick's validation, which checks positivity rather than
    type, and into a serializer that only accepts Decimal. That failure would
    appear only for prices like 200 exactly, which is the worst possible way to
    find out about it.
    """
    if isinstance(value, Decimal):
        text = format(value, "f")
    elif isinstance(value, bool):  # bool is an int; never a price
        raise MalformedFrameError(f"{frame}: {field} is a boolean")
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        raise MalformedFrameError(f"{frame}: {field} is {type(value).__name__}, not a number")

    try:
        return money.parse(text)
    except ValueError as exc:
        raise MalformedFrameError(f"{frame}: {field}={value!r} is not a decimal") from exc


def epoch_millis(frame: str, field: str, value: object) -> datetime:
    """Epoch milliseconds -> tz-aware UTC.

    Every feed in scope timestamps in integer milliseconds, and Tick refuses a
    naive datetime, so this is the only conversion any decoder needs.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise MalformedFrameError(f"{frame}: {field}={value!r} is not epoch millis")
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise MalformedFrameError(f"{frame}: {field}={value!r} is out of range") from exc


def load_frame(provider: str, raw: str) -> Any:
    """json.loads with prices kept out of the float zone.

    parse_float=Decimal is the whole reason decoders never need
    Decimal(repr(x)): the float is never constructed in the first place, so
    there is nothing to recover from. parse_int is deliberately left alone --
    epoch millis and sequence numbers are integers and should stay integers.

    Every decoder in this package goes through here, including the REST ones.
    `httpx.Response.json()` is forbidden: it parses with default hooks, so a
    price quoted as a JSON number arrives as a float, and no `float(` call
    appears for check_no_float_money.py or ruff to catch.
    """
    try:
        return json.loads(raw, parse_float=Decimal)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MalformedFrameError(f"{provider}: frame is not JSON: {exc}") from exc


# -- the REST half: historical bars and FX rates --------------------------------
#
# No BarProvider Protocol here. `providers/__init__.py` states the rule: this
# package is the one abstraction point and earns it by having two real
# implementations, and the equity bar source is gated on a credential nobody has
# entered yet. `ProviderBar` is a data shape rather than an interface, so it can
# land now; the Protocol lands with the second implementation.

# Generous, because these are batch calls inside a job rather than a request a
# person is waiting on: three years of klines is one 1000-row page.
REST_TIMEOUT_SECONDS = 30


class ProviderHttpError(Exception):
    """A REST call did not answer 200. Carries the status, or None for a
    transport failure that never got one."""

    def __init__(self, provider: str, status: int | None, detail: str) -> None:
        super().__init__(f"{provider}: HTTP {status if status is not None else 'error'}: {detail}")
        self.provider = provider
        self.status = status


class ProviderPagingError(Exception):
    """A paginated fetch did not terminate: too many pages, or a window that
    failed to advance. Raised rather than returning what we have, because a
    silently short history reads as a young instrument."""


@dataclass(frozen=True, slots=True)
class ProviderBar:
    """One daily OHLC bar, in the provider's own symbol space.

    `adjust_kind` travels with the bar because it is part of daily_bar's primary
    key and the provider is what decides it -- 'raw' is an observed OHLC for a
    settled date, 'back' is the whole series re-adjusted.
    """

    provider_symbol: str
    bar_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None
    # The instant the bar closed, as the provider reported it. daily_bar.as_of
    # is NOT NULL and the invariant is that it is the provider's timestamp, not
    # ours -- so a decoder that cannot find one has not finished decoding.
    as_of: datetime
    adjust_kind: str = RAW


@dataclass(frozen=True, slots=True)
class ProviderMinuteBar:
    """One minute of OHLCV, in the provider's own symbol space.

    Three differences from `ProviderBar`, all of them properties of the table this
    lands in rather than of the provider.

    `bucket` replaces `bar_date` **and** `as_of`. A minute bar's key *is* an instant,
    so there is no second timestamp to carry and nothing to invent -- which is the
    opposite of the daily case, where Alpaca gives a session start, no close, and
    `as_of` therefore has to be stated separately and honestly.

    There is no `adjust_kind`, because `minute_bar` has no such column. A minute bar
    is always the observed print: a back-adjusted intraday series would be a
    whole-series rewrite and no reader has asked for one.

    `trades` is the provider's own count and feeds `minute_bar.tick_count`, which is
    NOT NULL. It is **not** a tick count in the streamer's sense -- that column
    normally means "ticks we folded" and here it means "prints the venue reported".
    Both answer the question the column exists for, which is whether a bar rests on
    one print or thousands, and a decoder that left it at zero would claim a bar
    nobody traded.
    """

    provider_symbol: str
    bucket: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None
    trades: int


def rest_client(
    timeout: int = REST_TIMEOUT_SECONDS, headers: Mapping[str, str] | None = None
) -> Any:
    """One httpx.AsyncClient for a batch of calls, so the connection is reused.

    `headers` is on the client rather than on `get_json` because authentication belongs to
    the whole batch: a credential is per provider, a call is not. Keeping it out of
    `get_json` also keeps that function the one HTTP entry point with one shape, which is
    what the no-`.json()` rule depends on.
    """
    import httpx

    return httpx.AsyncClient(timeout=timeout, headers=dict(headers or {}))


async def get_json(
    client: Any, provider: str, url: str, params: Mapping[str, Any] | None = None
) -> Any:
    """GET, classify the status, and decode through load_frame.

    The only HTTP entry point in this package, which is what keeps the
    no-`.json()` rule in one place instead of in every decoder.
    """
    import httpx

    try:
        response = await client.get(url, params=dict(params or {}))
    except httpx.HTTPError as exc:
        raise ProviderHttpError(provider, None, str(exc)) from exc

    if response.status_code in (401, 403):
        raise ProviderAuthError(f"{provider}: rejected with HTTP {response.status_code}")
    if response.status_code != 200:
        raise ProviderHttpError(provider, response.status_code, response.text[:200])
    return load_frame(provider, response.text)


def bars_field(frame: str, row: Any, key: object) -> Any:
    """One field out of a decoded row, by index or by name, with a readable
    failure. Klines are positional arrays and Alpaca's bars are objects."""
    try:
        return row[key]
    except (TypeError, KeyError, IndexError) as exc:
        raise MalformedFrameError(f"{frame}: no field {key!r} in {type(row).__name__}") from exc


async def stream_quotes(
    provider: QuoteProvider,
    symbols: Sequence[str],
    *,
    stopping: asyncio.Event,
    connect: Connect | None = None,
) -> AsyncIterator[ProviderQuote]:
    """Connect, subscribe, and yield quotes until the socket ends or we stop.

    Returning is the contract, not raising. TickPipeline.consume treats a source
    that ends as a normal disconnect and the streamer's loop redials; an
    exception means "back off", which is right for a failed connect and wrong
    for a socket the peer closed.

    Shutdown is why recv is raced rather than awaited. The loops in this process
    are gathered, not cancelled, so each one has to return on its own when the
    stop event fires. A plain `async for` over the socket would block in recv
    until the next trade -- which on a quiet market is minutes -- and hold the
    process open past the container's grace period, turning SIGTERM into
    SIGKILL. That is the Unit 3 shutdown bug arriving through a different door.
    """
    if stopping.is_set():
        return

    connect = connect or _default_connect()
    malformed = 0

    async with _open(connect, provider) as ws:
        for frame in provider.subscribe_frames(symbols):
            await ws.send(frame)

        stop_wait = asyncio.ensure_future(stopping.wait())
        try:
            while not stopping.is_set():
                receive = asyncio.ensure_future(ws.recv())
                done, _ = await asyncio.wait(
                    (receive, stop_wait), return_when=asyncio.FIRST_COMPLETED
                )
                if receive not in done:
                    receive.cancel()
                    return

                try:
                    raw = receive.result()
                except _closed_errors() as exc:
                    log.info(
                        "provider socket closed",
                        extra={"provider": provider.name, "reason": str(exc)},
                    )
                    return

                if isinstance(raw, bytes | bytearray):
                    raw = bytes(raw).decode("utf-8", errors="replace")

                try:
                    quotes = provider.decode(raw)
                except MalformedFrameError as exc:
                    malformed += 1
                    # Once, not once per frame: a provider that changes its
                    # format changes it for every frame, and a log line per
                    # trade would bury the fact rather than report it.
                    if malformed == 1:
                        log.warning(
                            "undecodable frame, skipping",
                            extra={"provider": provider.name, "error": str(exc)},
                        )
                    continue

                for quote in quotes:
                    yield quote
        finally:
            stop_wait.cancel()
            if malformed:
                log.warning(
                    "connection ended with undecodable frames",
                    extra={"provider": provider.name, "malformed": malformed},
                )


@asynccontextmanager
async def _open(connect: Connect, provider: QuoteProvider) -> AsyncIterator[Any]:
    """Open the socket, turning a credential refusal into its own error.

    The endpoint is never logged: Finnhub carries the token in the query
    string, so the URL is a secret and a log line containing it is a leaked
    key that outlives the process.
    """
    stack = AsyncExitStack()
    # Only the open is inside the try. Wrapping the yield as well would put the
    # consumer's body under a handler that classifies handshake failures, so an
    # InvalidStatus raised anywhere downstream would be reported as our
    # credentials being wrong -- a status decided in the wrong place.
    try:
        ws = await stack.enter_async_context(connect(provider.endpoint()))
    except _handshake_error() as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (401, 403):
            log.error(
                "provider refused our credentials at the handshake; retrying will not help",
                extra={"provider": provider.name, "status": status},
            )
            raise ProviderAuthError(f"{provider.name}: rejected with HTTP {status}") from exc
        raise

    async with stack:
        yield ws


# How long to wait for the peer's half of the close handshake before dropping
# the socket. The library default is 10s, and the streamer's container grace
# period is 10s -- so a peer that is slow to answer a close puts the whole
# shutdown budget in its hands, and the process gets killed before the final
# flush of the in-progress minute.
#
# Measured, not guessed: with the default, a clean stop took 9.2s of a 10s
# grace period. Nothing is lost by hanging up rudely here, because by this
# point we have already stopped reading.
CLOSE_TIMEOUT_SECONDS = 2


def _default_connect() -> Connect:
    # Imported lazily so that decoding, which is what the tests exercise, does
    # not depend on the websocket library being importable.
    from websockets.asyncio.client import connect

    return partial(connect, close_timeout=CLOSE_TIMEOUT_SECONDS)


def _closed_errors() -> tuple[type[BaseException], ...]:
    from websockets.exceptions import ConnectionClosed

    return (ConnectionClosed, ConnectionError, asyncio.IncompleteReadError)


def _handshake_error() -> tuple[type[BaseException], ...]:
    from websockets.exceptions import InvalidStatus

    return (InvalidStatus,)
