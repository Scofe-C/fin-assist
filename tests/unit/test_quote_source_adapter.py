"""The provider-to-pipeline seam: provider symbols become instrument ids.

No database here. The alias lookup is the one thing this class does that needs
one, so it is replaced -- what is under test is the translation and what
happens to everything that does not translate.
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest

from app.domain.ticks import NO_SEQ
from app.providers.binance import BinanceQuoteProvider
from app.services.stream_sources import QuoteSourceAdapter
from tests.ws_fakes import FakeConnect, FakeSocket

BTC = (
    '{"e":"trade","E":1786673435910,"s":"BTCUSDT","t":6573233180,'
    '"p":"63613.95000000","q":"0.04000000","T":1786673435909,"m":false,"M":true}'
)
ETH = (
    '{"e":"trade","E":1786673435911,"s":"ETHUSDT","t":6573233181,'
    '"p":"2500.00000000","q":"1.00000000","T":1786673435909,"m":false,"M":true}'
)
ZERO_PRICE = (
    '{"e":"trade","E":1786673435912,"s":"BTCUSDT","t":6573233182,'
    '"p":"0","q":"1.00000000","T":1786673435909,"m":false,"M":true}'
)

def adapter(frames: list[str], aliases: dict[str, int], **kwargs) -> QuoteSourceAdapter:
    socket = FakeSocket(frames)
    source = QuoteSourceAdapter(
        BinanceQuoteProvider(),
        stopping=asyncio.Event(),
        connect=FakeConnect(socket),
        **kwargs,
    )

    async def _aliases() -> dict[str, int]:
        return aliases

    source._aliases = _aliases  # the one thing that would need a database
    source.socket = socket
    return source


@pytest.mark.asyncio
async def test_provider_symbols_become_instrument_ids():
    source = adapter([BTC], {"BTCUSDT": 2})
    ticks = [t async for t in source]

    assert len(ticks) == 1
    assert ticks[0].instrument_id == 2
    assert ticks[0].price == Decimal("63613.95")
    assert ticks[0].seq != NO_SEQ


@pytest.mark.asyncio
async def test_the_stored_src_is_the_provider_name():
    """Tick.src and instrument_alias.src are the same value set. If they drift,
    a tick can never be traced back to the alias row that produced it."""
    source = adapter([BTC], {"BTCUSDT": 2})
    ticks = [t async for t in source]
    assert ticks[0].src == "binance" == source.provider.name


@pytest.mark.asyncio
async def test_it_subscribes_to_exactly_what_the_alias_table_lists():
    """The alias table is the subscription list. Reading a second setting
    instead would make "subscribed but unmapped" representable, and that
    misconfiguration arrives as a healthy stream of unknown-instrument ticks
    rather than as an error."""
    source = adapter([BTC], {"BTCUSDT": 2, "ETHUSDT": 3})
    [t async for t in source]

    params = json.loads(source.socket.sent[0])["params"]
    assert params == ["btcusdt@trade", "ethusdt@trade"]


@pytest.mark.asyncio
async def test_an_unmapped_symbol_is_dropped_and_counted_not_guessed_at():
    source = adapter([BTC, ETH], {"BTCUSDT": 2})
    ticks = [t async for t in source]

    assert [t.instrument_id for t in ticks] == [2]
    assert source.unknown_symbols == 1


@pytest.mark.asyncio
async def test_an_impossible_tick_is_skipped_without_dropping_the_feed():
    """A frame can decode cleanly and still be a tick that cannot exist. Taking
    the connection down over one would lose every other symbol on it."""
    source = adapter([ZERO_PRICE, BTC], {"BTCUSDT": 2})
    ticks = [t async for t in source]

    assert len(ticks) == 1
    assert source.invalid_ticks == 1


@pytest.mark.asyncio
async def test_no_aliases_means_no_connection_at_all():
    """A socket with no subscriptions delivers nothing and looks exactly like a
    quiet market, so the probe would call an unusable feed healthy."""
    source = adapter([BTC], {})
    assert [t async for t in source] == []
    assert source._connect.urls == []


@pytest.mark.asyncio
async def test_it_reconnects_but_does_not_claim_continuity_it_cannot_have():
    """Binance is continuous; whatever the feed, a socket always reconnects."""
    source = adapter([BTC], {"BTCUSDT": 2})
    assert source.reconnects is True
    assert source.expects_continuous_ticks is True
    assert source.name == "binance"
