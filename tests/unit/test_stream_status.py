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
from decimal import Decimal

import pytest

from app.health.stream_status import (
    INSTANCES,
    KEY_PREFIX,
    StreamStatus,
    instance_of,
    market_open,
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
        "exchanges": ("XNAS", "XNYS"),
        "started_at": NOW - timedelta(hours=1),
        "last_tick_at": NOW - timedelta(seconds=5),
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
    base.update(overrides)
    return StreamStatus(**base)  # type: ignore[arg-type]


def test_recent_ticks_are_healthy():
    assert tick_fault(status(), NOW, MAX_AGE, open_now=True) is None


def test_silence_past_the_limit_is_a_fault():
    fault = tick_fault(
        status(last_tick_at=NOW - timedelta(seconds=120)), NOW, MAX_AGE, open_now=True
    )
    assert fault is not None
    assert "120s" in fault


def test_silence_from_a_source_that_promises_nothing_is_not_a_fault():
    """A one-shot replay finishing is success, not a dead feed."""
    assert (
        tick_fault(
            status(expects_ticks=False, last_tick_at=NOW - timedelta(hours=2)),
            NOW,
            MAX_AGE,
            open_now=True,
        )
        is None
    )


def test_no_tick_yet_within_the_grace_window_is_not_a_fault():
    """Otherwise the health check kills the container before its first tick.

    A restart loop caused entirely by the probe is the worst kind: the logs
    show a process that keeps starting, and nothing points at the check.
    """
    fresh = status(started_at=NOW - timedelta(seconds=30), last_tick_at=None)
    assert tick_fault(fresh, NOW, MAX_AGE, open_now=True) is None


def test_no_tick_at_all_past_the_grace_window_is_a_fault():
    stuck = status(started_at=NOW - timedelta(seconds=300), last_tick_at=None)
    fault = tick_fault(stuck, NOW, MAX_AGE, open_now=True)
    assert fault is not None
    assert "never delivered" in fault


@pytest.mark.parametrize("age", [89, 90])
def test_the_limit_is_inclusive(age: int):
    assert (
        tick_fault(
            status(last_tick_at=NOW - timedelta(seconds=age)), NOW, MAX_AGE, open_now=True
        )
        is None
    )


def test_the_fault_message_names_the_source():
    """The probe's output is the only thing a `docker inspect` shows."""
    fault = tick_fault(
        status(source="binance", last_tick_at=NOW - timedelta(seconds=600)),
        NOW,
        MAX_AGE,
        open_now=True,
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


# -- the calendar input, added when the equities probe started asking for it -----
#
# NOW is 2026-08-05 14:30 UTC: a Wednesday, inside XNAS's 13:30-20:00 session. That
# is deliberate rather than incidental -- every case below is stated against one
# instant, so "in session" and "shut" differ by the exchange or the date and never
# by a second clock nobody can see.


def test_a_shut_venue_makes_silence_correct_however_long_it_lasts():
    """The whole point of the flag flip. Finnhub promises ticks; 16:00 ET is not a
    breach of that promise, and before this input the only way to say so was to
    declare no promise at all and lose the in-session check with it."""
    assert (
        tick_fault(
            status(last_tick_at=NOW - timedelta(hours=9)), NOW, MAX_AGE, open_now=False
        )
        is None
    )


def test_an_unjudgeable_calendar_fails_open():
    """`None` is not `False` and both mean no fault, for different reasons.

    A health check that went red the day a committed calendar ran out would flap on
    every container at once, which is a worse failure than the gap it would close.
    """
    assert (
        tick_fault(
            status(last_tick_at=NOW - timedelta(hours=9)), NOW, MAX_AGE, open_now=None
        )
        is None
    )


def test_the_in_session_case_is_still_judged():
    """The control. If this passed under every `open_now`, the flip would be a no-op."""
    fault = tick_fault(
        status(last_tick_at=NOW - timedelta(seconds=600)), NOW, MAX_AGE, open_now=True
    )
    assert fault is not None


def test_an_absent_field_is_unjudgeable_and_an_empty_one_is_not():
    """Absent is not empty, and collapsing them breaks one path or the other.

    `None` is a probe deployed ahead of its streamer: reading that as "shut" would
    silently disable the check for the length of a rollout. `()` is a replay, which
    is bound by no venue and produces ticks at any hour -- reading *that* as
    unjudgeable would turn the tick check off for the feed the walking-skeleton
    acceptance drives.
    """
    absent, why_absent = market_open(None, NOW)
    assert absent is None
    assert "predates" in why_absent

    empty, why_empty = market_open((), NOW)
    assert empty is True
    assert "no venue constrains" in why_empty


def test_a_continuous_venue_is_always_open():
    """Crypto has no sessions, so the Binance path answers without a calendar and
    its behaviour is unchanged by any of this."""
    verdict, why = market_open(("CRYPTO",), NOW)
    assert verdict is True
    assert "continuously" in why


def test_a_us_equity_venue_is_open_inside_its_session_and_shut_outside():
    assert market_open(("XNAS",), NOW)[0] is True
    assert market_open(("XNAS",), NOW - timedelta(hours=3))[0] is False, "10:30 ET vs 07:30"
    assert market_open(("XNAS",), NOW + timedelta(days=3))[0] is False, "Saturday"


def test_any_open_venue_is_enough():
    """`any`, not `all`. One connection covers three exchanges and the question is
    whether it ought to be carrying data at all."""
    verdict, _ = market_open(("XNAS", "XSHG"), NOW)
    assert verdict is True, "XNAS is in session even though XSHG is shut"


def test_one_unjudgeable_venue_does_not_make_the_whole_set_unjudgeable():
    """The adversarial half of `any`: an uncovered exchange beside a covered one
    must not disable the check, or adding an A-share instrument to the equities
    feed would quietly switch its health off.

    Both orderings, because the loop returns on the first venue that answers -- so
    stated one way round this passes whatever the post-loop branch says.
    """
    assert market_open(("XNAS", "XSHE"), NOW)[0] is True
    assert market_open(("XSHE", "XNAS"), NOW)[0] is True


def test_a_shut_venue_beside_an_uncovered_one_is_shut_and_not_unjudgeable():
    """`len(unjudgeable) == len(exchanges)` rather than `if unjudgeable`, which a
    mutation of this branch survived until this case existed.

    Both answers are "no fault", so this is about the sentence the probe prints --
    the only string `docker inspect` shows. "Cannot say" sends somebody to re-run
    `capture_exchange_calendar.py`; "shut" is a complete answer needing nobody.
    """
    saturday = NOW + timedelta(days=3)
    verdict, why = market_open(("XNAS", "XSHE"), saturday)
    assert verdict is False, "XNAS is covered and shut, which is an answer"
    assert "no session" in why


def test_only_an_entirely_uncovered_set_is_unjudgeable():
    verdict, why = market_open(("XSHE",), NOW)
    assert verdict is None
    assert "no_calendar_for_exchange" in why


def test_past_the_capture_horizon_is_unjudgeable_and_says_so():
    """Not a data problem and not a shut venue: the capture cannot speak for the
    day. Named separately because the fix is re-running the capture script."""
    verdict, why = market_open(("XNAS",), NOW.replace(year=2030))
    assert verdict is None
    assert "beyond_valid_through" in why


@pytest.mark.asyncio
async def test_the_exchange_set_survives_a_round_trip():
    client = FakeRedis()
    published = status(exchanges=("ARCX", "XNAS", "XNYS"))
    await publish(client, published, 60, instance="finnhub")
    assert await read(client, "finnhub") == published


@pytest.mark.asyncio
async def test_a_record_written_without_the_field_reads_as_none_not_empty():
    """The rollout case, asserted rather than assumed. `read` must not raise, must
    not invent a venue, and must not answer `()` -- which is a different claim that
    would leave the check switched on against a record that cannot support it."""
    client = FakeRedis()
    await publish(client, status(), 60, instance="finnhub")
    await client.hdel(status_key("finnhub"), "exchanges")
    back = await read(client, "finnhub")
    assert back is not None
    assert back.exchanges is None


@pytest.mark.asyncio
async def test_an_empty_set_round_trips_as_empty_and_not_as_absent():
    """The other direction. A replay publishes `()`, and if that came back as
    `None` its feed would stop being judged at all."""
    client = FakeRedis()
    await publish(client, status(exchanges=()), 60, instance="binance")
    back = await read(client, "binance")
    assert back is not None
    assert back.exchanges == ()


# -- the rejected quantity, added because the count alone could not size the loss --


@pytest.mark.asyncio
async def test_the_rejected_quantity_round_trips_without_scientific_notation():
    """`normalize()` alone would emit `1E+4`, which neither Prometheus nor Decimal
    reads back as the same number. A large quantity is the case that finds it."""
    client = FakeRedis()
    big = Decimal("10000")
    await publish(client, status(rejected_volume=big), 60, instance="binance")
    assert client.hashes[status_key("binance")]["rejected_volume"] == "10000"
    back = await read(client, "binance")
    assert back is not None
    assert back.rejected_volume == big


@pytest.mark.asyncio
async def test_a_fractional_quantity_survives_as_itself():
    """Crypto quantities are not integers. `qty` is numeric(38,18) and a counter
    that rounded here would report a loss smaller than the one that happened."""
    client = FakeRedis()
    await publish(client, status(rejected_volume=Decimal("0.00000042")), 60, instance="binance")
    back = await read(client, "binance")
    assert back is not None
    assert back.rejected_volume == Decimal("0.00000042")


@pytest.mark.asyncio
async def test_an_absent_quantity_reads_as_none_and_not_as_zero():
    """The rollout case again, and here it matters more than for `exchanges`: a
    zero would say this feed has lost nothing, which is the claim the series was
    added to stop anybody making without measuring."""
    client = FakeRedis()
    await publish(client, status(), 60, instance="binance")
    await client.hdel(status_key("binance"), "rejected_volume", "rejected_volume_unknown")
    back = await read(client, "binance")
    assert back is not None
    assert back.rejected_volume is None
    assert back.rejected_volume_unknown is None


@pytest.mark.asyncio
async def test_a_real_zero_reads_back_as_zero():
    """The control. If absent and zero both came back `None` the distinction above
    would be untestable and the series would go missing on a healthy feed."""
    client = FakeRedis()
    await publish(client, status(rejected_volume=Decimal(0)), 60, instance="binance")
    back = await read(client, "binance")
    assert back is not None
    assert back.rejected_volume == Decimal(0)
    assert back.rejected_volume_unknown == 0
