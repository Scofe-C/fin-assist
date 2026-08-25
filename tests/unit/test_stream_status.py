"""tick_fault's branch table, and the record's naming and storage.

The branch table matters more than it looks. Every wrong answer here is
expensive in a specific way: a false positive restarts a healthy container in
a loop, and a false negative reports a streamer whose feed died an hour ago as
healthy.

`publish` and `read` had no test of any kind through five units of the key they
write -- only `tick_fault`, which is pure, was covered. They acquired one here
because this unit moves that key: one record per instance, so two streamer
processes stop overwriting each other. The fake client is twenty lines and
records its calls, which is what lets the HDEL-before-HSET ordering be asserted
rather than hoped for.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.health.stream_status import (
    INSTANCES,
    KEY_PREFIX,
    StreamStatus,
    instance_of,
    publish,
    read,
    status_key,
    tick_fault,
)

NOW = datetime(2026, 8, 5, 14, 30, 0, tzinfo=UTC)
MAX_AGE = 90


def status(**overrides) -> StreamStatus:
    base = {
        "source": "replay:dev.jsonl",
        "expects_ticks": True,
        "started_at": NOW - timedelta(hours=1),
        "last_tick_at": NOW - timedelta(seconds=5),
        "accepted": 10,
        "rejected": 0,
        "late": 0,
        "unknown_instrument": 0,
        "future_dated": 0,
        "bars_written": 2,
    }
    base.update(overrides)
    return StreamStatus(**base)  # type: ignore[arg-type]


def test_recent_ticks_are_healthy():
    assert tick_fault(status(), NOW, MAX_AGE) is None


def test_silence_past_the_limit_is_a_fault():
    fault = tick_fault(status(last_tick_at=NOW - timedelta(seconds=120)), NOW, MAX_AGE)
    assert fault is not None
    assert "120s" in fault


def test_silence_from_a_source_that_promises_nothing_is_not_a_fault():
    """A one-shot replay finishing is success, not a dead feed."""
    assert (
        tick_fault(
            status(expects_ticks=False, last_tick_at=NOW - timedelta(hours=2)), NOW, MAX_AGE
        )
        is None
    )


def test_no_tick_yet_within_the_grace_window_is_not_a_fault():
    """Otherwise the health check kills the container before its first tick.

    A restart loop caused entirely by the probe is the worst kind: the logs
    show a process that keeps starting, and nothing points at the check.
    """
    fresh = status(started_at=NOW - timedelta(seconds=30), last_tick_at=None)
    assert tick_fault(fresh, NOW, MAX_AGE) is None


def test_no_tick_at_all_past_the_grace_window_is_a_fault():
    stuck = status(started_at=NOW - timedelta(seconds=300), last_tick_at=None)
    fault = tick_fault(stuck, NOW, MAX_AGE)
    assert fault is not None
    assert "never delivered" in fault


@pytest.mark.parametrize("age", [89, 90])
def test_the_limit_is_inclusive(age: int):
    assert tick_fault(status(last_tick_at=NOW - timedelta(seconds=age)), NOW, MAX_AGE) is None


def test_the_fault_message_names_the_source():
    """The probe's output is the only thing a `docker inspect` shows."""
    fault = tick_fault(
        status(source="binance", last_tick_at=NOW - timedelta(seconds=600)), NOW, MAX_AGE
    )
    assert fault is not None
    assert "binance" in fault


# -- the naming authority -------------------------------------------------------


@pytest.mark.parametrize("source", INSTANCES)
def test_an_instance_is_its_own_stream_source_verbatim(source: str):
    """The derivation is the identity, which is the design and not an oversight.

    A mapping table would be a second thing to keep in step with STREAM_SOURCE.
    """
    assert instance_of(source) == source


def test_the_instance_set_is_exactly_what_stream_source_accepts():
    """The one seam where a fifth feed could become an un-nameable instance.

    `INSTANCES` is written out in `app.health` so that package does not import
    `app.settings`. That is a real decision and it costs this test: nothing else
    would notice a `Literal` gaining a member while the tuple did not.
    """
    from typing import get_args

    from app.settings import Settings

    declared = get_args(Settings.model_fields["stream_source"].annotation)
    assert set(INSTANCES) == set(declared)


def test_an_unknown_source_is_refused_by_name():
    """Named, because the fix is to change an environment variable.

    A KeyError or a silently-derived key would send somebody to read Redis.
    """
    with pytest.raises(ValueError, match="STREAM_SOURCE"):
        instance_of("kafka")


def test_each_instance_gets_its_own_key():
    assert status_key("binance") == f"{KEY_PREFIX}binance"
    assert status_key("finnhub") != status_key("binance")


# -- publish and read -----------------------------------------------------------


class FakeRedis:
    """Enough Redis to test a hash, plus the call log the ordering assertion needs."""

    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttls: dict[str, int] = {}
        self.calls: list[tuple[str, str]] = []

    async def hset(self, key, mapping):
        self.calls.append(("hset", key))
        self.hashes.setdefault(key, {}).update(mapping)

    async def hdel(self, key, *fields):
        self.calls.append(("hdel", key))
        for field in fields:
            self.hashes.get(key, {}).pop(field, None)

    async def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    async def expire(self, key, ttl):
        self.calls.append(("expire", key))
        self.ttls[key] = ttl


@pytest.mark.asyncio
async def test_a_published_record_reads_back_as_itself():
    client = FakeRedis()
    written = status(source="binance", accepted=41, rejected=2, bars_written=7)
    await publish(client, written, 30, instance="binance")
    assert await read(client, "binance") == written


@pytest.mark.asyncio
async def test_a_record_with_no_tick_yet_reads_back_with_none():
    client = FakeRedis()
    await publish(client, status(last_tick_at=None), 30, instance="binance")
    got = await read(client, "binance")
    assert got is not None
    assert got.last_tick_at is None


@pytest.mark.asyncio
async def test_a_restart_before_the_first_tick_does_not_inherit_the_old_one():
    """The defect: `last_tick_at_ms` was only ever written, never removed.

    A process that restarted and had not yet ticked republished every counter
    from zero over its own pre-restart timestamp, so the record read as a feed
    delivering normally. Masked while the only continuous source declared
    expects_ticks=False, and Binance declares True.
    """
    client = FakeRedis()
    await publish(client, status(last_tick_at=NOW - timedelta(seconds=5)), 30, instance="binance")
    await publish(client, status(last_tick_at=None, accepted=0), 30, instance="binance")

    got = await read(client, "binance")
    assert got is not None
    assert got.last_tick_at is None
    assert "last_tick_at_ms" not in client.hashes[status_key("binance")]


@pytest.mark.asyncio
async def test_the_stale_tick_is_removed_before_the_counters_are_written():
    """Order, because these are separate round trips against one hash.

    A reader takes the whole hash in one HGETALL, so an interleaved read sees
    either no-tick beside old counters (understates progress, harmless) or new
    counters beside a stale tick (the lie being removed). Only one ordering
    gives the first.
    """
    client = FakeRedis()
    await publish(client, status(last_tick_at=NOW), 30, instance="binance")
    client.calls.clear()
    await publish(client, status(last_tick_at=None), 30, instance="binance")

    kinds = [call for call, _ in client.calls]
    assert kinds.index("hdel") < kinds.index("hset")


@pytest.mark.asyncio
async def test_two_instances_do_not_overwrite_each_other():
    """The whole reason the key moved. Two publishers, two records, no mixing."""
    client = FakeRedis()
    await publish(client, status(source="binance", accepted=5), 30, instance="binance")
    await publish(client, status(source="finnhub_ws", accepted=99), 30, instance="finnhub")

    crypto = await read(client, "binance")
    equities = await read(client, "finnhub")
    assert crypto is not None and equities is not None
    assert (crypto.source, crypto.accepted) == ("binance", 5)
    assert (equities.source, equities.accepted) == ("finnhub_ws", 99)


@pytest.mark.asyncio
async def test_an_instance_that_never_published_reads_as_none():
    """None is "this instance has not spoken", which is not zeros and not "no
    streamer has spoken" either -- there is more than one now."""
    client = FakeRedis()
    await publish(client, status(), 30, instance="binance")
    assert await read(client, "finnhub") is None


@pytest.mark.asyncio
async def test_the_ttl_lands_on_the_instance_key():
    """Same backstop as the heartbeat, and it has to be on the key that moved."""
    client = FakeRedis()
    await publish(client, status(), 30, instance="binance")
    assert client.ttls == {status_key("binance"): 30}
