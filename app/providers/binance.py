"""Binance spot trade stream.

Keyless and open around the clock, which makes it the one feed in this project
whose fixtures can simply be captured whenever, and the reason it is the first
provider: everything the streamer does end to end can be exercised without a
market being open and without a credential.

Subscription goes over the socket rather than in the URL. Binance offers both,
and the URL form is shorter, but a reconnect then has to rebuild the URL from
the symbol list while the socket form replays the same frames the first
connection sent. One code path instead of two.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from app.providers.base import (
    MalformedFrameError,
    ProviderQuote,
    decimal_field,
    epoch_millis,
    load_frame,
)

# The market-data-only domain, not stream.binance.com. Two reasons, one
# empirical and one by design.
#
# Empirical: stream.binance.com answers the handshake with HTTP 451
# (Unavailable For Legal Reasons) from a Chinese IP, and 451 arrives as a
# handshake failure with no hint that the endpoint is fine and the *location*
# is the problem. data-stream.binance.vision speaks the identical protocol --
# same subscribe frame, same trade schema, same acknowledgement -- and answers
# normally. Verified by connecting to all of them: 451, 451, and OK.
#
# By design: this domain serves market data and nothing else. An endpoint that
# cannot accept an order is a better match for a project whose stated boundary
# is that it never places one.
ENDPOINT = "wss://data-stream.binance.vision/ws"

# Binance names streams in lowercase and echoes symbols back uppercase. The
# alias table stores the uppercase form, so the lowercasing happens here and
# nothing else has to know about it.
STREAM_SUFFIX = "@trade"


class BinanceQuoteProvider:
    name = "binance"

    # Crypto does not close. Silence here is a real fault, and the probe should
    # say so rather than wait for someone to notice a stale price.
    expects_continuous_ticks = True

    def endpoint(self) -> str:
        return ENDPOINT

    def subscribe_frames(self, symbols: Sequence[str]) -> list[str]:
        if not symbols:
            raise ValueError("binance: refusing to open a socket with no symbols")
        params = [f"{symbol.lower()}{STREAM_SUFFIX}" for symbol in symbols]
        return [json.dumps({"method": "SUBSCRIBE", "params": params, "id": 1})]

    def decode(self, raw: str) -> list[ProviderQuote]:
        frame = load_frame(self.name, raw)
        if not isinstance(frame, dict):
            raise MalformedFrameError(f"binance: frame is {type(frame).__name__}, not an object")

        # The subscribe acknowledgement: {"result": null, "id": 1}. A frame with
        # no event type is not a trade and not a problem.
        event = frame.get("e")
        if event is None:
            return []
        if event != "trade":
            return []

        symbol = frame.get("s")
        if not isinstance(symbol, str) or not symbol:
            raise MalformedFrameError(f"binance: trade frame has no symbol: {raw[:200]}")

        trade_id = frame.get("t")
        if isinstance(trade_id, bool) or not isinstance(trade_id, int):
            raise MalformedFrameError(f"binance: trade {symbol} has no integer id")

        return [
            ProviderQuote(
                provider_symbol=symbol,
                price=decimal_field("binance", "p", frame.get("p")),
                # T is the trade's own time; E is when Binance emitted the
                # event. Every price record carries the time the provider gave
                # the trade, not the time it reached us.
                as_of=epoch_millis("binance", "T", frame.get("T")),
                seq=trade_id,
                volume=decimal_field("binance", "q", frame.get("q")),
            )
        ]
