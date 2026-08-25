"""stream_quotes: the websocket mechanics both providers share.

None of this touches a network. The socket is injected, which is the whole
reason connect is a parameter -- the behaviour worth testing here is what
happens when a connection ends, stalls, or is refused, and all three are
awkward to arrange against a real endpoint and trivial against a fake one.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

from app.providers.base import (
    CLOSE_TIMEOUT_SECONDS,
    ProviderAuthError,
    _default_connect,
    stream_quotes,
)
from app.providers.binance import BinanceQuoteProvider
from tests.unit.test_compose_streamers import compose_streamers
from tests.ws_fakes import FakeConnect, FakeSocket

PROVIDER = BinanceQuoteProvider()

TRADE = (
    '{"e":"trade","E":1786673435910,"s":"BTCUSDT","t":6573233180,'
    '"p":"63613.95000000","q":"0.04000000","T":1786673435909,"m":false,"M":true}'
)


async def drain(connect, *, stopping=None, symbols=("BTCUSDT",)):
    stopping = stopping or asyncio.Event()
    return [
        q
        async for q in stream_quotes(PROVIDER, list(symbols), stopping=stopping, connect=connect)
    ]


@pytest.mark.asyncio
async def test_it_subscribes_before_reading():
    socket = FakeSocket([TRADE])
    connect = FakeConnect(socket)
    quotes = await drain(connect)

    assert socket.sent == PROVIDER.subscribe_frames(["BTCUSDT"])
    assert [q.price for q in quotes] == [Decimal("63613.95")]


@pytest.mark.asyncio
async def test_a_closed_connection_returns_rather_than_raising():
    """The contract TickPipeline.consume documents: returning is not failure.
    A raise means "back off", which is right for a refused connect and wrong
    for a socket the peer closed normally -- the caller's loop redials either
    way, but only one of them logs an error every time a websocket does the
    ordinary thing."""
    quotes = await drain(FakeConnect(FakeSocket([TRADE], then="close")))
    assert len(quotes) == 1


@pytest.mark.asyncio
async def test_a_second_connection_resubscribes():
    """Why subscribe_frames returns a list rather than being sent once at
    startup: a reconnect is a new socket that knows nothing, and it has to
    replay exactly the frames the first one sent. The streamer's loop is what
    calls this a second time -- here the two calls stand in for that."""
    first, second = FakeSocket([TRADE]), FakeSocket([TRADE])
    connect = FakeConnect(sockets=[first, second])

    assert len(await drain(connect)) == 1
    assert len(await drain(connect)) == 1

    assert connect.urls == [PROVIDER.endpoint()] * 2
    assert first.sent == second.sent == PROVIDER.subscribe_frames(["BTCUSDT"])


@pytest.mark.asyncio
async def test_a_dropped_connection_also_returns():
    quotes = await drain(FakeConnect(FakeSocket([TRADE], then="error")))
    assert len(quotes) == 1


@pytest.mark.asyncio
async def test_a_silent_socket_still_returns_when_the_process_stops():
    """The Unit 3 shutdown bug arriving through a different door.

    The loops in the streamer are gathered, not cancelled, so each has to
    return on its own when the stop event fires. A plain `async for` over a
    websocket blocks in recv until the next trade -- minutes, on a quiet
    market -- which holds the process open past the container's grace period
    and turns SIGTERM into SIGKILL, losing the final flush.
    """
    stopping = asyncio.Event()
    socket = FakeSocket([TRADE], then="silent")

    async def stop_shortly():
        await asyncio.sleep(0.05)
        stopping.set()

    asyncio.ensure_future(stop_shortly())
    quotes = await asyncio.wait_for(drain(FakeConnect(socket), stopping=stopping), timeout=2)
    assert len(quotes) == 1


@pytest.mark.asyncio
async def test_an_already_stopping_process_never_opens_a_socket():
    stopping = asyncio.Event()
    stopping.set()
    connect = FakeConnect(FakeSocket([TRADE]))

    assert await drain(connect, stopping=stopping) == []
    assert connect.urls == [], "no connection should be opened during shutdown"


@pytest.mark.asyncio
async def test_one_undecodable_frame_does_not_end_the_stream():
    """A feed will eventually send something unexpected. Dropping a connection
    that is otherwise delivering trades is a worse answer than skipping the
    frame and counting it."""
    socket = FakeSocket(["<html>maintenance</html>", TRADE, "{oops"])
    quotes = await drain(FakeConnect(socket))
    assert len(quotes) == 1


@pytest.mark.asyncio
async def test_bytes_frames_are_decoded_as_utf8():
    socket = FakeSocket([])
    socket.frames = [TRADE.encode("utf-8")]
    quotes = await drain(FakeConnect(socket))
    assert len(quotes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_a_refused_credential_is_its_own_error(status: int):
    """Captured for real: Finnhub answers a bad token with HTTP 401 at the
    handshake, before any frame exists. Undistinguished it looks like an
    ordinary failed connect, and the loop redials forever while the logs never
    say the key is wrong."""
    response = Response(status, "Unauthorized", None)
    connect = FakeConnect(raises=InvalidStatus(response))

    with pytest.raises(ProviderAuthError, match=str(status)):
        await drain(connect)


def test_the_close_handshake_cannot_eat_the_shutdown_budget():
    """Measured, not theoretical. With the library's 10s default close_timeout,
    a clean `docker compose stop streamer` took 9.2s of a 10s grace period --
    0.8s from having SIGTERM escalate to SIGKILL and losing the final flush,
    which is the Unit 3 failure exactly. With this value it takes 2.4s.

    The number has to stay well under compose's stop_grace_period, so the test
    names that relationship rather than just the constant.
    """
    connect = _default_connect()
    assert connect.keywords["close_timeout"] == CLOSE_TIMEOUT_SECONDS

    # Read from compose rather than restated, so shortening the grace period
    # without revisiting this fails here instead of at 2am on a deploy.
    #
    # Every streamer service, not a named one. This used to index
    # compose["services"]["streamer"], which asserted the property for whichever
    # service happened to be called that -- so adding a second streamer could
    # ship one with no grace period at all, and renaming the first turned the
    # test into a KeyError rather than a failure that says what is wrong.
    services = compose_streamers()
    assert services, "no streamer service to check"
    for name, service in sorted(services.items()):
        grace = service["stop_grace_period"]
        assert grace.endswith("s"), f"{name}: {grace!r}"
        assert CLOSE_TIMEOUT_SECONDS * 2 < int(grace[:-1]), (
            f"{name} allows {grace} for a shutdown that takes up to "
            f"{CLOSE_TIMEOUT_SECONDS * 2}s"
        )


@pytest.mark.asyncio
async def test_other_handshake_failures_are_left_alone():
    """A 503 is transient. Turning it into an auth error would tell someone to
    go and check a credential that is perfectly fine."""
    connect = FakeConnect(raises=InvalidStatus(Response(503, "Service Unavailable", None)))

    with pytest.raises(InvalidStatus):
        await drain(connect)
