"""Binance decoder, driven by frames captured from the live endpoint.

Everything here is a pure function over strings. The fixture is the contract:
if Binance changes its trade frame, these fail, and the decoder is what
changes -- not the fixture.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.ticks import NO_SEQ
from app.providers.base import MalformedFrameError
from app.providers.binance import BinanceQuoteProvider
from tests.provider_fixtures import load

RECORDING = load("binance")
PROVIDER = BinanceQuoteProvider()


def decoded_trades():
    quotes = []
    for frame in RECORDING.frames:
        quotes.extend(PROVIDER.decode(frame))
    return quotes


def test_the_fixture_is_captured_not_hand_written():
    """The reason this provider went first. If someone replaces the recording
    with something they typed, the decoder stops being tested against reality
    and nothing else would notice."""
    assert RECORDING.provisional is False
    assert RECORDING.header["captured_at"]
    assert "binance" in RECORDING.header["endpoint"]


def test_every_captured_frame_decodes():
    quotes = decoded_trades()
    assert len(quotes) > 50, "the recording should carry a useful number of trades"


def test_the_subscribe_acknowledgement_decodes_to_nothing():
    """{"result": null, "id": 1} is the first frame on every connection. It is
    not a trade and it is not an error; a decoder that raised here would fail
    on every single connect."""
    assert PROVIDER.decode('{"result":null,"id":1}') == []


def test_prices_and_volumes_are_decimal_never_float():
    for quote in decoded_trades():
        assert isinstance(quote.price, Decimal)
        assert isinstance(quote.volume, Decimal)
        assert quote.price > 0


def test_price_precision_survives_exactly():
    """Binance sends prices as strings with eight decimal places. Through a
    float, 63613.95 does not come back as 63613.95."""
    frame = next(f for f in RECORDING.frames if '"e":"trade"' in f)
    raw_price = json.loads(frame)["p"]
    quote = PROVIDER.decode(frame)[0]
    assert quote.price == Decimal(raw_price)
    assert str(quote.price) == raw_price


def test_timestamps_are_utc_aware_and_come_from_the_trade_not_the_event():
    """E is when Binance emitted the event; T is when the trade happened. Every
    price record carries the provider's time for the trade itself.

    The E-differs-from-T case is asserted to exist rather than checked only
    when it happens to occur: if every captured frame had E == T, a decoder
    reading the wrong field would pass this test while the assertion that
    catches it never ran.
    """
    trades = [json.loads(f) for f in RECORDING.frames if '"e":"trade"' in f]
    differing = [r for r in trades if r["E"] != r["T"]]
    assert differing, "the recording cannot distinguish T from E; recapture it"

    for record in differing[:20]:
        quote = PROVIDER.decode(json.dumps(record))[0]
        assert quote.as_of.tzinfo is not None
        assert quote.as_of == datetime.fromtimestamp(record["T"] / 1000, tz=UTC)
        assert quote.as_of != datetime.fromtimestamp(record["E"] / 1000, tz=UTC)


def test_the_trade_id_becomes_the_sequence_number():
    quotes = decoded_trades()
    assert all(q.seq != NO_SEQ for q in quotes)
    # Binance ids are monotonic within a symbol, which is what makes them
    # usable as a tie-break when two trades share a millisecond.
    assert [q.seq for q in quotes] == sorted(q.seq for q in quotes)


def test_symbols_come_back_uppercase_matching_the_alias_table():
    assert {q.provider_symbol for q in decoded_trades()} == {"BTCUSDT"}


def test_subscribe_lowercases_the_stream_name():
    frames = PROVIDER.subscribe_frames(["BTCUSDT", "ETHUSDT"])
    assert len(frames) == 1, "Binance takes every symbol in one frame"
    assert json.loads(frames[0])["params"] == ["btcusdt@trade", "ethusdt@trade"]


def test_subscribing_to_nothing_is_refused():
    with pytest.raises(ValueError, match="no symbols"):
        PROVIDER.subscribe_frames([])


# -- malformed input -----------------------------------------------------------

@pytest.mark.parametrize(
    "raw",
    [
        "not json at all",
        "",
        "[1, 2, 3]",
        '{"e":"trade","s":"BTCUSDT","t":1,"p":"x","q":"1","T":1786673435910}',
        '{"e":"trade","s":"BTCUSDT","t":1,"p":"1","q":"1","T":"not-millis"}',
        '{"e":"trade","s":"","t":1,"p":"1","q":"1","T":1786673435910}',
        '{"e":"trade","s":"BTCUSDT","t":"nope","p":"1","q":"1","T":1786673435910}',
    ],
)
def test_malformed_frames_raise_rather_than_produce_a_half_quote(raw: str):
    with pytest.raises(MalformedFrameError):
        PROVIDER.decode(raw)


def test_an_unknown_event_type_is_ignored_not_an_error():
    """Binance adds stream types over time. A frame we do not handle is not a
    frame we should die on -- it is one to skip."""
    assert PROVIDER.decode('{"e":"depthUpdate","s":"BTCUSDT"}') == []
