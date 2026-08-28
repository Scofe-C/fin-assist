"""The exec probe: which keys it reads, and what it refuses as an argument.

`probe.py` had no test at all before this, and this unit gave it the thing worth
pinning: the argument is a process *kind*, and which streamer a container is
comes from its own STREAM_SOURCE. That is what keeps the healthcheck line
identical in both streamer services, so it is asserted here rather than left as
a property of a compose file nobody diffs.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.health import probe
from app.health.heartbeat import beat
from app.health.stream_status import StreamStatus, publish


class _FakeSettings:
    heartbeat_interval_seconds = 10
    heartbeat_stale_factor = 3
    stream_tick_max_age_seconds = 90

    def __init__(self, stream_source: str = "binance"):
        self.stream_source = stream_source


class FakeRedis:
    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}
        self.read: list[str] = []

    async def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update(mapping)

    async def hdel(self, key, *fields):
        for field in fields:
            self.hashes.get(key, {}).pop(field, None)

    async def hget(self, key, field):
        self.read.append(key)
        return self.hashes.get(key, {}).get(field)

    async def hgetall(self, key):
        self.read.append(key)
        return dict(self.hashes.get(key, {}))

    async def expire(self, key, ttl):
        pass


# The venues each feed's subscriptions really sit on. A record must carry its own
# source's, or `market_open` judges a continuous feed against the equity calendar.
EXCHANGES = {"binance": ("CRYPTO",), "finnhub_ws": ("XNAS", "XNYS")}


def status(source: str, **overrides) -> StreamStatus:
    base = {
        "source": source,
        "expects_ticks": True,
        "exchanges": EXCHANGES[source],
        "started_at": datetime.now(UTC) - timedelta(hours=1),
        "last_tick_at": datetime.now(UTC) - timedelta(seconds=3),
        "accepted": 10,
        "rejected": 0,
        "duplicates": 0,
        "rejected_volume": Decimal(0),
        "rejected_volume_unknown": 0,
        "late": 0,
        "unknown_instrument": 0,
        "future_dated": 0,
        "bars_written": 1,
    }
    return StreamStatus(**{**base, **overrides})


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch):
    """A live client plus settings, with the source selectable per test."""
    client = FakeRedis()

    def install(stream_source: str = "binance") -> FakeRedis:
        monkeypatch.setattr(probe, "get_settings", lambda: _FakeSettings(stream_source))

        async def open_client():
            return client

        async def close_client():
            return None

        monkeypatch.setattr(probe, "open_client", open_client)
        monkeypatch.setattr(probe, "close_client", close_client)
        return client

    return install


# -- the argument is a kind ------------------------------------------------------


def test_an_instance_name_is_a_usage_error_and_not_a_second_spelling():
    """The decision, pinned. ROLES is kinds, so both streamer services in compose
    pass the same argument and neither spells its own instance.

    If this ever returns 0 or 1, somebody has widened ROLES into a list of
    processes and the two healthcheck lines have quietly stopped being
    interchangeable.
    """
    assert probe.main(["probe", "streamer-crypto"]) == 2
    assert probe.main(["probe", "streamer-equities"]) == 2
    assert probe.main(["probe", "streamer:binance"]) == 2


def test_no_argument_and_too_many_are_both_usage_errors():
    assert probe.main(["probe"]) == 2
    assert probe.main(["probe", "streamer", "binance"]) == 2


def test_the_kinds_offered_stay_two():
    """The usage line is built from ROLES, and it is the message somebody reads
    after typing the wrong thing -- so it must not advertise a spelling that does
    not work."""
    assert probe.ROLES == ("streamer", "worker")


# -- which keys each kind reads -------------------------------------------------


@pytest.mark.asyncio
async def test_a_streamer_reads_only_its_own_instance(wired):
    """The whole point of the split. A probe reading another instance's record
    would call this container healthy on the strength of a different feed.
    """
    client = wired("binance")
    await beat(client, "streamer", 30, instance="binance")
    await beat(client, "streamer", 30, instance="finnhub")
    await publish(client, status("binance"), 30, instance="binance")
    await publish(client, status("finnhub_ws"), 30, instance="finnhub")
    client.read.clear()

    healthy, message = await probe.check("streamer")

    assert healthy, message
    assert set(client.read) == {"hb:streamer:binance", "stream:status:binance"}


@pytest.mark.asyncio
async def test_the_worker_reads_its_bare_key_and_no_stream_status(wired):
    """hb:worker did not move, and a worker has no feed to judge."""
    client = wired("binance")
    await beat(client, "worker", 30)
    client.read.clear()

    healthy, message = await probe.check("worker")

    assert healthy, message
    assert client.read == ["hb:worker"]


@pytest.mark.asyncio
async def test_one_predicate_decides_both_keys(wired):
    """These used to be decided separately -- the heartbeat by the argument, the
    stream status by a literal comparison against "streamer" -- so a renamed role
    would have kept its heartbeat check and silently dropped its tick check,
    which is the half that matters for a streamer.
    """
    client = wired("finnhub")
    await beat(client, "streamer", 30, instance="finnhub")
    await publish(client, status("finnhub_ws"), 30, instance="finnhub")
    client.read.clear()

    await probe.check("streamer")

    suffixes = {key.rsplit(":", 1)[-1] for key in client.read}
    assert suffixes == {"finnhub"}, "both keys must resolve to the same instance"


# -- the verdicts ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_instance_that_never_beat_is_unhealthy_and_says_which(wired):
    client = wired("binance")
    await beat(client, "streamer", 30, instance="finnhub")  # the other one is fine

    healthy, message = await probe.check("streamer")

    assert not healthy
    assert "no heartbeat recorded" in message
    assert message.startswith("streamer:binance:")


@pytest.mark.asyncio
async def test_a_stalled_heartbeat_names_the_instance(wired):
    """The message is the only string docker inspect shows, and with two
    streamers "streamer: heartbeat stalled 47s" does not say which feed died."""
    client = wired("binance")
    stale = (datetime.now(UTC) - timedelta(seconds=300)).isoformat()
    client.hashes["hb:streamer:binance"] = {"beat_at": stale, "pid": "1"}

    healthy, message = await probe.check("streamer")

    assert not healthy
    assert message.startswith("streamer:binance: heartbeat stalled")


@pytest.mark.asyncio
async def test_a_silent_continuous_feed_is_unhealthy_though_the_process_is_alive(wired):
    """The reason the probe reads two records at all: a connected and silent
    socket looks exactly like a healthy process from the outside."""
    client = wired("binance")
    await beat(client, "streamer", 30, instance="binance")
    await publish(
        client,
        status("binance", last_tick_at=datetime.now(UTC) - timedelta(seconds=600)),
        30,
        instance="binance",
    )

    healthy, message = await probe.check("streamer")

    assert not healthy
    assert "no tick" in message
    assert message.startswith("streamer:binance:")


@pytest.mark.asyncio
async def test_a_healthy_streamer_names_its_instance_too(wired):
    """And says which of the reasons it was. "healthy" over a live crypto socket
    and "healthy" over a shut equity venue are the same word for two situations,
    and a crypto record judged on the equity calendar reads as the second at
    every hour outside 09:30-16:00 ET -- so the tick check silently stops
    running, which is what this string catches.
    """
    client = wired("binance")
    await beat(client, "streamer", 30, instance="binance")
    await publish(client, status("binance"), 30, instance="binance")

    healthy, message = await probe.check("streamer")

    assert healthy
    assert message.startswith("streamer:binance: healthy")
    assert "CRYPTO trades continuously" in message


@pytest.mark.asyncio
async def test_a_stream_source_that_is_not_an_instance_is_a_message_not_a_traceback(wired):
    """Resolved inside the try on purpose. A healthcheck that raises hands
    docker inspect a stack trace and an exit code it did not choose."""
    wired("kafka")

    healthy, message = await probe.check("streamer")

    assert not healthy
    assert "STREAM_SOURCE" in message
    assert message.startswith("streamer:")


@pytest.mark.asyncio
async def test_a_redis_outage_is_unhealthy_rather_than_an_exception(wired):
    client = wired("binance")

    async def broken(key, field):
        raise ConnectionError("redis is down")

    client.hget = broken  # type: ignore[method-assign]

    healthy, message = await probe.check("streamer")

    assert not healthy
    assert "cannot read heartbeat" in message
