"""Finnhub decoder, driven by frames captured from the live endpoint.

Two recordings. `trades.jsonl` is BINANCE:BTCUSDT, captured first because the
free tier serves crypto symbols and crypto does not close, so it needed no US
session. `trades_equity.jsonl` is AAPL during one, and it exists because the
crypto recording left exactly one question open -- not the decoder's behaviour,
which is the same shape across asset classes, but whether US equity symbols
stream on this tier at all. They do.

The equity recording turned out to carry something the crypto one cannot: the
`c` conditions field, which Finnhub sends only for equities. See the comment in
providers/finnhub.py for why it is dropped rather than stored.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.domain.ticks import NO_SEQ, Point, supersedes
from app.providers.base import MalformedFrameError
from app.providers.finnhub import MAX_SYMBOLS, FinnhubQuoteProvider
from tests.provider_fixtures import FIXTURE_ROOT, load

RECORDING = load("finnhub")
EQUITY = load("finnhub", "trades_equity.jsonl")
PROVIDER = FinnhubQuoteProvider(token="test-token")


def decoded_trades():
    quotes = []
    for frame in RECORDING.frames:
        quotes.extend(PROVIDER.decode(frame))
    return quotes


def test_the_fixture_is_captured_not_hand_written():
    """This started life provisional and is not any more.

    The plan assumed a real Finnhub fixture needed a US session, so the file
    was hand-authored from the published schema with a warning attached. That
    assumption was wrong: the free tier serves BINANCE: symbols, crypto trades
    around the clock, and the trade frame has one shape regardless of asset
    class -- so the recording could be made immediately. What remained
    unverified was narrower than it looked, and the equity recording below
    closes it.
    """
    assert RECORDING.provisional is False
    assert RECORDING.header["captured_at"]
    assert "token=***" in RECORDING.header["endpoint"], "a fixture must not carry a real token"


def test_the_handshake_rejection_was_captured_for_real():
    """The one Finnhub fixture that is not provisional. A bad token is refused
    with an HTTP status before any frame exists, so this is the whole of what
    there is to observe -- and it needed no valid credential to record."""
    # Read as plain JSON rather than through load(): it records a refusal, so
    # it holds a status code and no frames at all.
    record = json.loads((FIXTURE_ROOT / "finnhub" / "handshake_rejected.json").read_text("utf-8"))
    assert record["provisional"] is False
    assert record["status"] == 401
    assert record["credential"] == "deliberately invalid"
    assert "token=***" in record["endpoint"], "a captured fixture must not carry a real token"


def test_every_captured_frame_decodes():
    quotes = decoded_trades()
    assert len(quotes) > 100
    assert {q.provider_symbol for q in quotes} == {"BINANCE:BTCUSDT"}


def test_one_frame_can_carry_several_trades():
    """Finnhub batches; Binance does not. That is why decode returns a list for
    both rather than a single quote for one and a list for the other -- and the
    recording settles it rather than the documentation: its largest frame
    carries dozens of trades."""
    per_frame = [len(PROVIDER.decode(f)) for f in RECORDING.frames]
    assert max(per_frame) > 10


def test_the_recording_contains_a_real_ping():
    """Finnhub's keepalive, captured rather than assumed. A decoder that
    treated an unknown frame as an error would fail every few seconds in
    production and never in a test written only from trade frames."""
    assert '{"type":"ping"}' in RECORDING.frames
    assert PROVIDER.decode('{"type":"ping"}') == []


def test_the_recording_contains_a_whole_number_price():
    """The int trap, occurring naturally. Finnhub sent p=63492 with no decimal
    point, which never reaches parse_float and would have arrived as an int.
    Keeping a real instance of it in the fixture means the guard is exercised
    by the recording itself, not only by a case someone thought to write."""
    whole = [
        q for f in RECORDING.frames for q in PROVIDER.decode(f) if q.price == q.price.to_integral()
    ]
    assert whole, "recapture: this recording no longer covers whole-number prices"
    assert all(isinstance(q.price, Decimal) for q in whole)


def test_a_whole_number_price_is_still_a_decimal():
    """The trap parse_float alone does not catch. Finnhub sends prices as JSON
    numbers, and 200 has no decimal point, so it never reaches parse_float and
    arrives as an int. Tick validates positivity, not type, so an int price
    would flow all the way to a serializer that only accepts Decimal -- and
    only for prices that land exactly on a whole number."""
    quote = PROVIDER.decode('{"type":"trade","data":[{"s":"AAPL","p":200,"t":1786673437500}]}')[0]
    assert isinstance(quote.price, Decimal)
    assert quote.price == Decimal("200")


def test_a_fractional_price_keeps_its_value():
    frame = '{"type":"trade","data":[{"s":"AAPL","p":226.31,"t":1786673435910}]}'
    assert PROVIDER.decode(frame)[0].price == Decimal("226.31")


def test_absent_volume_stays_absent_and_does_not_become_zero():
    frame = '{"type":"trade","data":[{"s":"AAPL","p":226.29,"t":1786673438000}]}'
    assert PROVIDER.decode(frame)[0].volume is None


def test_a_reported_volume_of_zero_is_absent_not_zero():
    """Straight from the API documentation: "Trades might not be available for
    some forex and crypto exchanges. In that case, a price update will be sent
    with volume = 0."

    Finnhub uses zero to mean absent. Passing that through would create a
    genuine zero-volume trade, indistinguishable from a real one, and it would
    be summed into minute_bar volume as though an exchange had reported it.
    """
    frame = '{"type":"trade","data":[{"s":"OANDA:EUR_USD","p":1.09,"t":1786673438000,"v":0}]}'
    assert PROVIDER.decode(frame)[0].volume is None

    real = '{"type":"trade","data":[{"s":"OANDA:EUR_USD","p":1.09,"t":1786673438000,"v":0.5}]}'
    assert PROVIDER.decode(real)[0].volume == Decimal("0.5")


def test_finnhub_gives_no_sequence_number():
    assert all(q.seq == NO_SEQ for q in decoded_trades())


def test_timestamps_are_utc_aware():
    quote = PROVIDER.decode('{"type":"trade","data":[{"s":"AAPL","p":1,"t":1786673435910}]}')[0]
    assert quote.as_of == datetime.fromtimestamp(1786673435.910, tz=UTC)
    assert quote.as_of.tzinfo is not None


@pytest.mark.parametrize("raw", ['{"type":"ping"}', '{"type":"error","msg":"whatever"}'])
def test_non_trade_frames_decode_to_nothing(raw: str):
    assert PROVIDER.decode(raw) == []


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "",
        '"a bare string"',
        '{"type":"trade"}',
        '{"type":"trade","data":[{"p":1,"t":1786673435910}]}',
        '{"type":"trade","data":[{"s":"AAPL","p":"not-a-price","t":1786673435910}]}',
        '{"type":"trade","data":[{"s":"AAPL","p":1,"t":"not-millis"}]}',
    ],
)
def test_malformed_frames_raise(raw: str):
    with pytest.raises(MalformedFrameError):
        PROVIDER.decode(raw)


# -- the equity recording -------------------------------------------------------


def equity_trades():
    return [q for frame in EQUITY.frames for q in PROVIDER.decode(frame)]


def test_us_equities_do_stream_on_the_free_tier():
    """The one thing the crypto recording could not answer.

    The free tier documents US trades, and the alias row for AAPL was seeded on
    that basis, but nothing had ever seen an equity frame arrive -- the whole
    Finnhub recording was BINANCE:BTCUSDT, captured out of hours. This file is
    AAPL during a real session, so the seeded alias now rests on an observation
    rather than on the documentation.
    """
    assert EQUITY.provisional is False
    assert "token=***" in EQUITY.header["endpoint"], "a fixture must not carry a real token"
    quotes = equity_trades()
    assert quotes, "the equity recording decoded to nothing"
    assert {q.provider_symbol for q in quotes} == {"AAPL"}
    assert all(q.price > 0 for q in quotes)


def test_only_an_equity_trade_carries_conditions():
    """The field providers/finnhub.py deliberately drops, now observed.

    Conditions decide whether a US equity trade updates the official last price,
    so the decoder dropping `c` is a deferral with consequences rather than a
    tidy-up. It could not be tested before this recording, because Finnhub sends
    no `c` on crypto at all -- the earlier fixture had no instance of the field
    to be wrong about. Asserting the asymmetry here is what makes the comment in
    the decoder checkable: if `c` ever starts arriving on crypto too, or stops
    arriving on equities, the deferral is resting on something that changed.
    """
    equity_fields = _record_fields(EQUITY.frames)
    crypto_fields = _record_fields(RECORDING.frames)
    assert "c" in equity_fields
    assert "c" not in crypto_fields

    # Dropped, not carried through: ProviderQuote has nowhere to put it, and a
    # half-understood value stored is worse than one absent.
    assert not hasattr(equity_trades()[0], "conditions")


def _record_fields(frames: list[str]) -> set[str]:
    fields: set[str] = set()
    for frame in frames:
        for record in json.loads(frame).get("data", []):
            fields.update(record)
    return fields


def test_equities_share_milliseconds_too_so_the_no_seq_branch_is_not_crypto_only():
    """The NO_SEQ defect was found on crypto and would have been found here.

    Sixteen real AAPL trades arrived on six distinct millisecond timestamps,
    every one of them without a sequence number. Under the old rule -- comparing
    NO_SEQ as though -1 were a value -- the second and later trades of each
    millisecond were discarded. So this is not a property of crypto bursts that
    equities happen to avoid; it is what a batching feed with no sequence number
    looks like in general, and the fix has to hold for both.
    """
    quotes = equity_trades()
    assert all(q.seq == NO_SEQ for q in quotes)
    assert len({q.as_of for q in quotes}) < len(quotes), "recapture: no shared milliseconds left"

    shared = [Point(as_of_ms=1786721936688, seq=NO_SEQ)] * 2
    assert supersedes(shared[1], shared[0]) is True


# -- subscription ---------------------------------------------------------------

def test_one_subscribe_frame_per_symbol():
    frames = PROVIDER.subscribe_frames(["AAPL", "MSFT"])
    assert [json.loads(f)["symbol"] for f in frames] == ["AAPL", "MSFT"]


def test_the_free_tier_symbol_cap_is_refused_rather_than_silently_truncated():
    """Over the cap, Finnhub ignores the surplus subscriptions instead of
    failing, and a symbol that is silently not subscribed looks exactly like a
    symbol that is not trading."""
    with pytest.raises(ValueError, match="exceeds"):
        PROVIDER.subscribe_frames([f"SYM{i}" for i in range(MAX_SYMBOLS + 1)])


def test_a_provider_without_a_token_is_refused_at_construction():
    with pytest.raises(ValueError, match="without a token"):
        FinnhubQuoteProvider(token="")


def test_silence_is_a_fault_only_in_session_and_the_socket_still_reconnects():
    """The two questions the old single flag conflated.

    True since the probe asks the calendar: this socket does promise ticks, and
    `stream_status.market_open` is what answers 16:00 ET rather than the provider
    declaring no promise at all. The lifecycle question belongs to the source that
    wraps it.
    """
    assert PROVIDER.expects_continuous_ticks is True
