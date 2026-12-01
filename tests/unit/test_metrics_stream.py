"""The two per-instance metric helpers. `app/api/metrics.py` had no test at all.

It acquired one here because this unit made both helpers enumerate: the streamer
kind now has one process per feed, so the label set grew and the loop had to go
somewhere. Where it went is the load-bearing part -- see the `# HELP` test.

`render()` itself is not exercised: it opens a database connection, so it belongs
to the contract tier. Everything decided per instance is decided in these two
functions, which take their client and their instance list as arguments precisely
so this file can exist.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.api.metrics import COUNTERS, _heartbeat_ages, _render, _stream_series
from app.health.heartbeat import beat
from app.health.stream_status import StreamStatus, publish

TWO = ("binance", "finnhub")


class FakeRedis:
    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}

    async def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update(mapping)

    async def hdel(self, key, *fields):
        for field in fields:
            self.hashes.get(key, {}).pop(field, None)

    async def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    async def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    async def expire(self, key, ttl):
        pass


class BrokenRedis(FakeRedis):
    async def hget(self, key, field):
        raise ConnectionError("redis is down")

    async def hgetall(self, key):
        raise ConnectionError("redis is down")


def status(source: str, **overrides) -> StreamStatus:
    base = {
        "source": source,
        "expects_ticks": True,
        "exchanges": ("XNAS", "XNYS"),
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
        "bars_written": 2,
    }
    return StreamStatus(**{**base, **overrides})


@pytest.mark.asyncio
async def test_each_instance_gets_its_own_labelled_sample():
    client = FakeRedis()
    await beat(client, "worker", 30)
    for instance in TWO:
        await beat(client, "streamer", 30, instance=instance)

    labels = [label for label, _ in await _heartbeat_ages(client, TWO)]
    assert {"role": "worker"} in labels
    assert {"role": "streamer", "instance": "binance"} in labels
    assert {"role": "streamer", "instance": "finnhub"} in labels


@pytest.mark.asyncio
async def test_the_worker_sample_carries_no_instance_label():
    """So `fin_heartbeat_age_seconds{role="worker"}` matches exactly what it
    matched before this became per-instance. An empty label is not the same
    selector as an absent one."""
    client = FakeRedis()
    await beat(client, "worker", 30)

    worker = [label for label, _ in await _heartbeat_ages(client, TWO) if label["role"] == "worker"]
    assert worker == [{"role": "worker"}]


@pytest.mark.asyncio
async def test_a_declared_instance_that_never_beat_emits_no_sample():
    """Missing is not zero, at the instance level. A dead feed must not export
    an age of 0 seconds, which would read as a heartbeat that just landed."""
    client = FakeRedis()
    await beat(client, "streamer", 30, instance="binance")

    instances = [
        label.get("instance") for label, _ in await _heartbeat_ages(client, TWO)
    ]
    assert "binance" in instances
    assert "finnhub" not in instances


@pytest.mark.asyncio
async def test_one_help_line_per_metric_however_many_instances_report():
    """The bug this structure exists to avoid.

    `_render` emits `# HELP` and `# TYPE` for any non-empty sample list, so a
    loop placed *around* it rather than inside the helpers ships two
    `# HELP fin_stream_last_tick_age_seconds` lines. That is invalid exposition
    format, and nothing else in this module would notice: the samples would all
    be present and correctly labelled.
    """
    client = FakeRedis()
    for instance, source in (("binance", "binance"), ("finnhub", "finnhub_ws")):
        await beat(client, "streamer", 30, instance=instance)
        await publish(client, status(source), 30, instance=instance)

    ages, counts, _ = await _stream_series(client, TWO)
    output = "\n".join(
        _render("fin_heartbeat_age_seconds", "h", await _heartbeat_ages(client, TWO))
        + _render("fin_stream_last_tick_age_seconds", "h", ages)
        + _render("fin_stream_ticks_total", "h", counts)
    )

    assert len(ages) == 2, "both instances should report a tick age"
    assert len(counts) == 12, "six outcomes per instance"
    for name in (
        "fin_heartbeat_age_seconds",
        "fin_stream_last_tick_age_seconds",
        "fin_stream_ticks_total",
    ):
        assert output.count(f"# HELP {name} ") == 1, name
        assert output.count(f"# TYPE {name} ") == 1, name


def test_the_tick_series_is_a_counter_and_everything_else_a_gauge():
    """`fin_stream_ticks_total` only grows within a streamer's lifetime, so it is a
    counter; declared as a gauge, `rate()` would not handle its restart resets."""
    sample = [({}, 3)]
    assert "# TYPE fin_stream_ticks_total counter" in _render("fin_stream_ticks_total", "h", sample)
    assert "# TYPE fin_outbox_pending gauge" in _render("fin_outbox_pending", "h", sample)
    assert COUNTERS == {"fin_stream_ticks_total"}


@pytest.mark.asyncio
async def test_the_tick_series_carries_both_the_process_and_the_writer():
    """`instance` is the process, `src` is the provider that wrote the record --
    `finnhub` against `finnhub_ws`. Both, so the tick-age series can be joined to
    the heartbeat series: "the process is up and its feed is silent"."""
    client = FakeRedis()
    await publish(client, status("finnhub_ws"), 30, instance="finnhub")

    ages, _, _ = await _stream_series(client, TWO)
    assert ages[0][0] == {"instance": "finnhub", "src": "finnhub_ws"}


@pytest.mark.asyncio
async def test_an_instance_with_no_tick_yet_reports_counts_but_no_age():
    client = FakeRedis()
    await publish(client, status("binance", last_tick_at=None), 30, instance="binance")

    ages, counts, _ = await _stream_series(client, TWO)
    assert ages == []
    assert len(counts) == 6


@pytest.mark.asyncio
async def test_a_redis_outage_blanks_every_instance_together():
    """One try around the whole loop rather than one per instance, because they
    share the connection -- a half-populated scrape would invite an alert on the
    difference between two instances when the real fact is that Redis is down."""
    client = BrokenRedis()
    assert await _heartbeat_ages(client, TWO) == []
    assert await _stream_series(client, TWO) == ([], [], [])


def test_the_declared_list_is_read_and_not_scanned():
    """Declared rather than discovered: the label set is a function of tracked
    configuration, which is the only thing that lets it be pinned against
    compose. Scanning `hb:streamer*` would make it a function of live Redis."""
    from app.settings import Settings

    assert Settings(stream_instances="binance,finnhub").declared_streamers == TWO
    assert Settings(stream_instances=" binance , finnhub ").declared_streamers == TWO
    assert Settings(stream_instances="binance,,").declared_streamers == ("binance",)
    assert Settings(stream_instances="").declared_streamers == ()
