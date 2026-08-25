"""The ingest loop's one decision, and how the process refuses to start.

The loop's decision -- after the source ends, redial or idle? -- is the only
thing in the streamer that is not either the pipeline's job or resilient_loop's,
and until Unit 4 it was answered by the wrong flag. Those tests drive
ingest_body directly rather than the loop around it, so none of them waits out a
reconnect interval.

The startup refusal is here because the default stack now starts a feed that
needs a credential, so "no FINNHUB_API_KEY" went from an opt-in mistake to the
ordinary state of a fresh clone.
"""

from __future__ import annotations

import asyncio
import logging

import pytest

from app.services import stream_sources, streamer
from app.services.streamer import ingest_body
from app.settings import MissingSecretError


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


# -- refusing to start ----------------------------------------------------------


class _Settings:
    """Just the fields main() reads before build_source can fail."""

    heartbeat_interval_seconds = 10
    heartbeat_stale_factor = 3
    stream_flush_interval_seconds = 5
    stream_replay_path = ""
    stream_replay_mode = "once"

    def __init__(self, stream_source: str) -> None:
        self.stream_source = stream_source

    def require_secret(self, field: str) -> str:
        raise MissingSecretError(
            f"environment variable {field.upper()} is not set; see .env.example"
        )


async def test_a_missing_credential_is_a_named_exit_and_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, caplog
):
    """`restart: unless-stopped` loops this, so whatever it says it says
    repeatedly -- and a JSON record with a trace_id is greppable through
    scripts/logs.py where a bare traceback on stderr is not.

    Exit 2 rather than 1: a configuration error, the same code the probe uses for
    a usage error, and one that retrying can never fix.

    Asserted through the real `build_source`, not a stubbed raise, because the
    thing worth pinning is that the provider seam still raises MissingSecretError
    on this path at all.
    """
    monkeypatch.setattr(streamer, "get_settings", lambda: _Settings("finnhub"))
    monkeypatch.setattr(stream_sources, "get_settings", lambda: _Settings("finnhub"))
    monkeypatch.setattr(streamer, "configure", lambda *a, **k: None)

    async def unreachable(*args, **kwargs):
        raise AssertionError("open_pool must not be reached without a source")

    monkeypatch.setattr(streamer, "open_pool", unreachable)

    with caplog.at_level(logging.ERROR):
        with pytest.raises(SystemExit) as exc:
            await streamer.main()

    assert exc.value.code == 2
    records = [r for r in caplog.records if r.message == "streamer cannot start"]
    assert records, "the failure was not logged as a record"
    assert records[0].instance == "finnhub"
    assert "FINNHUB_API_KEY" in records[0].error


async def test_a_source_needing_no_credential_gets_past_that_branch(
    monkeypatch: pytest.MonkeyPatch,
):
    """The other half: the refusal must be about the credential and not about
    build_source being called at all. `none` needs nothing, so this reaches the
    pool -- which is the next thing main() does."""
    monkeypatch.setattr(streamer, "get_settings", lambda: _Settings("none"))
    monkeypatch.setattr(stream_sources, "get_settings", lambda: _Settings("none"))
    monkeypatch.setattr(streamer, "configure", lambda *a, **k: None)

    reached = False

    async def marker():
        nonlocal reached
        reached = True
        raise RuntimeError("stop here")

    monkeypatch.setattr(streamer, "open_pool", marker)

    with pytest.raises(RuntimeError, match="stop here"):
        await streamer.main()
    assert reached
