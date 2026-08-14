"""The ingest loop's one decision: after the source ends, redial or idle?

This is the only thing in the streamer that is not either the pipeline's job
or resilient_loop's, and until Unit 4 it was answered by the wrong flag. The
tests drive ingest_body directly rather than the loop around it, so no test
here waits out a reconnect interval.
"""

from __future__ import annotations

import asyncio

import pytest

from app.services.streamer import ingest_body


class FakeSource:
    """Only the three members of the TickSource protocol are needed here."""

    def __init__(self, *, expects: bool, reconnects: bool) -> None:
        self.name = "fake"
        self.expects_continuous_ticks = expects
        self.reconnects = reconnects


class FakePipeline:
    def __init__(self) -> None:
        self.consumed = 0

    async def consume(self, source, stopping: asyncio.Event) -> None:
        self.consumed += 1


async def finishes_within(coro, millis: int) -> bool:
    # Milliseconds as int, like Sleeper in stream_sources -- the no-float gate
    # applies to test code too, and durations are int or timedelta here.
    try:
        await asyncio.wait_for(coro, timeout=millis / 1000)
    except TimeoutError:
        return False
    return True


@pytest.mark.asyncio
async def test_a_reconnecting_source_returns_so_the_loop_goes_round_again():
    """The regression this guards: a websocket to a market that closes wants
    expects_continuous_ticks=False, and while one flag answered both questions
    that value also meant "never reconnect". The socket would drop once and the
    streamer would sit there idle, reporting itself healthy, forever."""
    pipeline = FakePipeline()
    stopping = asyncio.Event()
    source = FakeSource(expects=False, reconnects=True)

    body = ingest_body(pipeline, source, stopping)
    assert await finishes_within(body(), 500)
    assert pipeline.consumed == 1


@pytest.mark.asyncio
async def test_a_finite_source_idles_instead_of_replaying_itself():
    pipeline = FakePipeline()
    stopping = asyncio.Event()
    source = FakeSource(expects=False, reconnects=False)

    body = ingest_body(pipeline, source, stopping)
    task = asyncio.create_task(body())
    assert not await finishes_within(asyncio.shield(task), 50)

    stopping.set()
    assert await finishes_within(task, 500)
    assert pipeline.consumed == 1


@pytest.mark.asyncio
async def test_stopping_mid_pass_never_idles():
    """Shutdown must not be lengthened by the idle path. Whatever the source
    promises, a stop already signalled means return now."""
    pipeline = FakePipeline()
    stopping = asyncio.Event()
    stopping.set()
    source = FakeSource(expects=False, reconnects=False)

    body = ingest_body(pipeline, source, stopping)
    assert await finishes_within(body(), 500)


@pytest.mark.asyncio
@pytest.mark.parametrize("expects", [True, False])
@pytest.mark.parametrize("reconnects", [True, False])
async def test_only_reconnects_decides_whether_the_body_returns(expects: bool, reconnects: bool):
    """All four combinations are legal, which is the point of splitting them:
    Binance is (True, True), Finnhub is (False, True), a live replay file is
    (True, False) and a one-shot replay is (False, False). Across all four the
    outcome tracks `reconnects` and never `expects` -- which is the property
    that was untrue while one flag answered both questions."""
    pipeline = FakePipeline()
    stopping = asyncio.Event()
    body = ingest_body(pipeline, FakeSource(expects=expects, reconnects=reconnects), stopping)

    task = asyncio.create_task(body())
    assert await finishes_within(asyncio.shield(task), 50) is reconnects

    stopping.set()
    assert await finishes_within(task, 500)
