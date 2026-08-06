"""The Lua CAS against a real Redis.

The point of this file is the first test: the ordering rule has two
implementations, one in Python and one in Lua, and they are driven over the
same case table. Everything else here is about the store's contract -- absent
is not zero, the TTL is set on writes that land.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.ticks import NO_SEQ, Point, Tick, from_epoch_ms, supersedes
from app.store import lastprice as lp
from tests.ordering_cases import CASES

pytestmark = pytest.mark.asyncio

IID = 4242
TTL = 90


def tick_at(as_of_ms: int, seq: int, price: str = "100.00", iid: int = IID) -> Tick:
    return Tick(
        instrument_id=iid,
        price=Decimal(price),
        as_of=from_epoch_ms(as_of_ms),
        src="test",
        seq=seq,
    )


@pytest.mark.parametrize(
    ("label", "stored", "candidate", "expected"),
    CASES,
    ids=[case[0] for case in CASES],
)
async def test_lua_and_python_agree_on_every_case(redis_client, label, stored, candidate, expected):
    """One rule, two implementations, one case table.

    Redis has no equivalent of `WHERE excluded.as_of > existing.as_of`, so the
    comparison has to run inside the server to be atomic, which means Lua. The
    cost of that is a second implementation -- and a second implementation of
    anything drifts unless something makes it impossible. This is that thing.
    """
    if stored is not None:
        await lp.put(redis_client, tick_at(*stored, price="1.00"), TTL)

    accepted = await lp.put(redis_client, tick_at(*candidate, price="2.00"), TTL)

    assert accepted is expected, f"lua disagreed: {label}"
    assert (
        supersedes(Point(*candidate), Point(*stored) if stored else None) is expected
    ), f"python disagreed: {label}"


async def test_a_rejected_tick_leaves_the_stored_value_untouched(redis_client):
    winner = tick_at(1_770_000_000_000, 5, price="100.00")
    await lp.put(redis_client, winner, TTL)
    await lp.put(redis_client, tick_at(1_769_999_999_000, 9, price="1.00"), TTL)

    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.price == Decimal("100.00")
    assert stored.seq == 5


async def test_absent_is_none_and_not_a_price_of_zero(redis_client):
    """Block 01 section 4 clause 3. Redis has no persistence, so this is the
    state after every restart, not an edge case."""
    assert await lp.get(redis_client, 999_999) is None


async def test_round_trip_preserves_the_decimal_exactly(redis_client):
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1, price="61250.10"), TTL)
    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.price == Decimal("61250.10")


async def test_millisecond_timestamps_survive_the_round_trip(redis_client):
    moment = datetime(2026, 8, 5, 14, 23, 1, 250000, tzinfo=UTC)
    tick = Tick(instrument_id=IID, price=Decimal("1"), as_of=moment, src="test", seq=1)
    await lp.put(redis_client, tick, TTL)
    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.as_of == moment


async def test_the_ttl_is_set_on_an_accepted_write(redis_client):
    """Without it a dead feed leaves a price behind that looks current forever."""
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1), TTL)
    ttl = await redis_client.ttl(lp.key(IID))
    assert 0 < ttl <= TTL


async def test_a_rejected_write_does_not_refresh_the_ttl(redis_client):
    """A source repeating itself must not be able to keep a stale key alive.

    Otherwise a feed that reconnects and replays the same last tick every few
    seconds would hold a frozen price at full TTL indefinitely, and every
    reader would see it as fresh.
    """
    await lp.put(redis_client, tick_at(1_770_000_000_000, 5), 1000)
    await redis_client.expire(lp.key(IID), 30)
    await lp.put(redis_client, tick_at(1_770_000_000_000, 5), 1000)
    assert await redis_client.ttl(lp.key(IID)) <= 30


async def test_the_key_expires(redis_client):
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1), 1)
    await redis_client.expire(lp.key(IID), 0)
    assert await lp.get(redis_client, IID) is None


async def test_instruments_do_not_share_a_key(redis_client):
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1, "10.00", iid=1), TTL)
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1, "20.00", iid=2), TTL)
    first = await lp.get(redis_client, 1)
    second = await lp.get(redis_client, 2)
    assert first is not None and second is not None
    assert (first.price, second.price) == (Decimal("10"), Decimal("20"))


async def test_a_tick_without_a_sequence_number_round_trips_as_the_sentinel(redis_client):
    await lp.put(redis_client, tick_at(1_770_000_000_000, NO_SEQ), TTL)
    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.seq == NO_SEQ


async def test_the_script_survives_a_flushed_script_cache(redis_client):
    """SCRIPT FLUSH is what a Redis restart looks like to a long-lived client.

    register_script sends EVALSHA and falls back to EVAL on NOSCRIPT, so this
    should be invisible. If it ever stops being invisible, the streamer starts
    failing every tick after Redis restarts -- while looking perfectly healthy.
    """
    await lp.put(redis_client, tick_at(1_770_000_000_000, 1), TTL)
    await redis_client.script_flush()
    assert await lp.put(redis_client, tick_at(1_770_000_000_001, 1), TTL) is True


async def test_writes_at_the_same_instant_serialise_in_sequence_order(redis_client):
    """A burst of same-millisecond trades is the case seq exists for."""
    base = 1_770_000_000_000
    for seq in (3, 1, 4, 2):
        await lp.put(redis_client, tick_at(base, seq, price=f"{100 + seq}.00"), TTL)
    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.seq == 4


async def test_expiry_and_a_fresh_write_do_not_resurrect_the_old_ordering(redis_client):
    """After a key expires the next tick starts from cold, whatever its age.

    This is the cold-start clause meeting the CAS: a key that aged out must not
    leave behind an invisible high-water mark that rejects the feed's next
    tick.
    """
    await lp.put(redis_client, tick_at(1_770_000_000_000, 99), TTL)
    await redis_client.delete(lp.key(IID))
    assert await lp.put(redis_client, tick_at(1_769_000_000_000, 1), TTL) is True


async def test_ttl_is_derived_from_the_exchange_threshold():
    """Not a Redis test -- the arithmetic that produces the TTL argument."""
    from app.domain.staleness import DEFAULT_ALERT_MAX_AGE_SECONDS, alert_max_age_seconds
    from app.services.ingest_stream import TTL_FACTOR

    assert alert_max_age_seconds("CRYPTO") * TTL_FACTOR == 90
    assert alert_max_age_seconds("XNAS") * TTL_FACTOR == 180
    # An exchange we have no entry for fails towards the shortest tolerance,
    # so an unknown instrument goes absent sooner rather than lingering.
    assert alert_max_age_seconds("NOT_A_MIC") == DEFAULT_ALERT_MAX_AGE_SECONDS
    assert DEFAULT_ALERT_MAX_AGE_SECONDS == min(30, 60, 180)


async def test_stale_reads_are_the_caller_s_job_not_the_store_s(redis_client):
    """get() returns what is stored; it does not decide what counts as stale.

    Deliberate: the alert side and the display side use different thresholds
    for the same key (Block 03), so a store that filtered by one of them would
    be wrong for the other.
    """
    old = (datetime.now(UTC) - timedelta(days=1)).replace(microsecond=250000)
    await lp.put(
        redis_client,
        Tick(instrument_id=IID, price=Decimal("1"), as_of=old, src="test", seq=1),
        TTL,
    )
    stored = await lp.get(redis_client, IID)
    assert stored is not None
    assert stored.as_of == old
