"""Finnhub trade stream.

Session-based and credentialed, which is what makes it the harder of the two
providers and the reason Binance landed first: every property of this feed that
matters can only be observed while a US market is open and with a real key.

The decoder is tested against real captured frames, which took less than the
design expected: the free tier serves `BINANCE:` crypto symbols, and crypto
does not close, so the recording did not have to wait for a US session. The
trade frame has one shape across asset classes.

What that leaves genuinely unverified is narrow: whether US *equity* symbols
stream on the free tier. Only an open market answers that, and it matters --
Finnhub has already moved one endpoint from free to premium once, and the
equity path is the one this project actually needs.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal

from app.providers.base import (
    MalformedFrameError,
    ProviderQuote,
    decimal_field,
    epoch_millis,
    load_frame,
)

ENDPOINT = "wss://ws.finnhub.io"

# The free tier caps concurrent websocket symbols. Exceeding it does not fail
# loudly -- the extra subscriptions are simply ignored, which looks exactly
# like a quiet market. Better to refuse than to run a feed that is silently
# missing symbols.
MAX_SYMBOLS = 50

# From the API documentation: "1 API key can only open 1 connection at a time."
#
# This is a deployment constraint rather than a code one, and it is invisible
# until it bites: running the capture script while the streamer is up, or two
# environments sharing a key, does not produce an error anyone will see. The
# feed simply goes quiet for one of them -- and quiet is exactly what a
# session-based feed is supposed to look like out of hours.
CONNECTIONS_PER_KEY = 1

# Finnhub also sends a "c" field on trades: a list of trade condition codes.
# Unused today and deliberately dropped rather than stored half-understood --
# for US equities the conditions determine whether a trade updates the official
# last price, so if valuation ever needs that distinction this is where it
# comes from.


class FinnhubQuoteProvider:
    # finnhub_ws, not finnhub: this value is stored in instrument_alias.src and
    # Tick.src, and the REST path against the same instruments arrives later as
    # finnhub_rest. One string now, or a rename migration then.
    name = "finnhub_ws"

    # Health, not lifecycle. US equity sessions close, so silence at 16:00 ET is
    # correct rather than a fault -- and False is now stricter than it needs to be:
    # `market_clock.session_containing` can say when the venue is open, so silence
    # *during* a session is a fault nothing currently detects. The socket must
    # still be redialled when it drops -- that is TickSource.reconnects.
    expects_continuous_ticks = False

    def __init__(self, token: str) -> None:
        if not token:
            raise ValueError("finnhub_ws: refusing to connect without a token")
        self._token = token

    def endpoint(self) -> str:
        return f"{ENDPOINT}?token={self._token}"

    def subscribe_frames(self, symbols: Sequence[str]) -> list[str]:
        if not symbols:
            raise ValueError("finnhub_ws: refusing to open a socket with no symbols")
        if len(symbols) > MAX_SYMBOLS:
            raise ValueError(
                f"finnhub_ws: {len(symbols)} symbols exceeds the {MAX_SYMBOLS} the free tier "
                "accepts; the surplus would be dropped silently"
            )
        # One frame per symbol, unlike Binance. This is why subscribe_frames
        # returns a list rather than a single frame.
        return [json.dumps({"type": "subscribe", "symbol": symbol}) for symbol in symbols]

    def decode(self, raw: str) -> list[ProviderQuote]:
        frame = load_frame(self.name, raw)
        if not isinstance(frame, dict):
            raise MalformedFrameError(
                f"finnhub_ws: frame is {type(frame).__name__}, not an object"
            )

        kind = frame.get("type")
        if kind != "trade":
            # ping, and the error frame an invalid token produces. Neither is a
            # trade and neither is a malformed frame.
            return []

        data = frame.get("data")
        if not isinstance(data, list):
            raise MalformedFrameError(f"finnhub_ws: trade frame has no data list: {raw[:200]}")

        quotes: list[ProviderQuote] = []
        for record in data:
            if not isinstance(record, dict):
                raise MalformedFrameError("finnhub_ws: trade record is not an object")

            symbol = record.get("s")
            if not isinstance(symbol, str) or not symbol:
                raise MalformedFrameError("finnhub_ws: trade record has no symbol")

            volume = record.get("v")
            quotes.append(
                ProviderQuote(
                    provider_symbol=symbol,
                    price=decimal_field("finnhub_ws", "p", record.get("p")),
                    as_of=epoch_millis("finnhub_ws", "t", record.get("t")),
                    # Finnhub gives no per-trade sequence number. NO_SEQ says
                    # "absent" rather than 0, which would be a real sequence and
                    # would order wrongly against a feed that has one.
                    volume=_optional_decimal(volume),
                )
            )
        return quotes


def _optional_decimal(value: object) -> Decimal | None:
    """Volume is optional on Finnhub, and zero means optional too.

    From the API documentation: "Trades might not be available for some forex
    and crypto exchanges. In that case, a price update will be sent with
    volume = 0."

    So Finnhub uses zero to mean absent -- the one conflation this codebase
    refuses to propagate. Passed through as Decimal(0) it becomes a genuine
    zero-volume trade, indistinguishable from a real one, and it would be
    summed into minute_bar volume as though the exchange had reported it.
    Mapped to None it stays what it actually is: a price, with no volume
    behind it.
    """
    if value is None:
        return None
    volume = decimal_field("finnhub_ws", "v", value)
    return None if volume == 0 else volume
