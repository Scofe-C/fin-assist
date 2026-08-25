"""The heartbeat's keys, and the instance component the streamer kind grew.

`heartbeat.py` had no unit test at all before this. It got one because the
streamer became more than one process: `ROLES` stays a tuple of two *kinds*, and
the streamer kind carries an instance while the worker does not. That asymmetry
is the part worth pinning -- `hb:worker` not moving is what let this change reach
nothing that watches the worker.
"""

from __future__ import annotations

import pytest

from app.health.heartbeat import ROLES, STREAMER, age, beat, key


class FakeRedis:
    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttls: dict[str, int] = {}

    async def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update(mapping)

    async def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    async def expire(self, key, ttl):
        self.ttls[key] = ttl


def test_the_worker_key_did_not_move():
    """Load-bearing. Nothing that reads `hb:worker` had to learn about instances,
    so this change is not breaking for the kind that has only ever had one."""
    assert key("worker") == "hb:worker"


def test_a_streamer_instance_gets_its_own_key():
    assert key(STREAMER, "binance") == "hb:streamer:binance"
    assert key(STREAMER, "finnhub") == "hb:streamer:finnhub"


def test_the_kinds_stay_two():
    """`ROLES` is kinds and not processes, which is why the probe's argv gate
    needs no new values and both compose healthchecks read identically."""
    assert ROLES == ("streamer", "worker")
    assert STREAMER in ROLES


@pytest.mark.asyncio
async def test_a_beat_lands_on_the_instance_key_and_is_read_back_from_it():
    client = FakeRedis()
    await beat(client, STREAMER, 30, instance="binance")

    assert set(client.hashes) == {"hb:streamer:binance"}
    assert client.ttls == {"hb:streamer:binance": 30}
    assert await age(client, STREAMER, instance="binance") is not None


@pytest.mark.asyncio
async def test_one_instance_beating_says_nothing_about_the_other():
    """The absent-is-not-zero rule, one level down.

    A silent feed beside a healthy one is a different fact from both processes
    being dead, and a caller that reads an absent instance as an absent kind
    loses exactly that distinction.
    """
    client = FakeRedis()
    await beat(client, STREAMER, 30, instance="binance")

    assert await age(client, STREAMER, instance="binance") is not None
    assert await age(client, STREAMER, instance="finnhub") is None


@pytest.mark.asyncio
async def test_an_instance_beat_is_not_visible_on_the_bare_kind_key():
    """Nothing should read `hb:streamer` any more, and if something does it must
    get an honest absence rather than one instance standing in for the kind."""
    client = FakeRedis()
    await beat(client, STREAMER, 30, instance="binance")
    assert await age(client, STREAMER) is None
