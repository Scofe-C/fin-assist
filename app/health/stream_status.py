"""What the streamer publishes about itself, beyond "still turning".

The heartbeat answers "is the process alive". For the streamer that is not the
question worth asking. A websocket that is connected and silent looks exactly
like a healthy process from the outside: the loop turns, the heartbeat lands,
and no price has moved for ten minutes. Block 01 calls this out -- the
streamer's probe has to be last_tick_age, not liveness.

So the streamer publishes a second record, and the probe reads both.
Deliberately a separate key rather than more fields on hb:streamer: "the
process is alive" and "data is arriving" are different facts with different
consequences, and merging them into one record is how you end up unable to
tell a dead process from a dead feed.

Two fields decide whether tick age is even a fault:

  expects_ticks   whether *this* source is supposed to produce a continuous
                  stream. A one-shot replay finishing is success. A looping
                  replay or a 24/7 crypto socket going quiet is not. Without
                  this flag the probe cannot tell the two apart and has to
                  either cry wolf or say nothing.
  started_at      grace. At startup last_tick_at is legitimately absent, and
                  a probe that failed on absence would kill the container
                  before its first tick could arrive -- a restart loop caused
                  entirely by the health check.

A market-hours source (US equities via Finnhub) needs a third input this record
cannot carry: outside a session, silence is correct. market_clock exists as of
Unit 26a and can answer it, so the blocker is no longer the calendar -- it is
that StreamStatus is per *source* and names no exchanges, and one Finnhub
connection covers XNAS, XNYS and ARCX at once. Teaching it would mean adding a
field to a record that is already published to Redis, where a running streamer
and a redeployed probe disagree for the length of a rollout. Until then such a
source declares expects_ticks=False and is covered by the heartbeat alone.
Claiming to check something we cannot check would be worse than the gap.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from redis.asyncio import Redis

from app.domain.ticks import from_epoch_ms, to_epoch_ms

KEY = "stream:status"


@dataclass(frozen=True, slots=True)
class StreamStatus:
    source: str
    expects_ticks: bool
    started_at: datetime
    last_tick_at: datetime | None
    accepted: int
    rejected: int
    late: int
    unknown_instrument: int
    future_dated: int
    bars_written: int


async def publish(client: Redis, status: StreamStatus, ttl_seconds: int) -> None:
    mapping: dict[str, str] = {
        "source": status.source,
        "expects_ticks": "1" if status.expects_ticks else "0",
        "started_at_ms": str(to_epoch_ms(status.started_at)),
        "accepted": str(status.accepted),
        "rejected": str(status.rejected),
        "late": str(status.late),
        "unknown_instrument": str(status.unknown_instrument),
        "future_dated": str(status.future_dated),
        "bars_written": str(status.bars_written),
    }
    if status.last_tick_at is not None:
        mapping["last_tick_at_ms"] = str(to_epoch_ms(status.last_tick_at))
    await client.hset(KEY, mapping=mapping)
    # Same backstop as the heartbeat: after kill -9 the key expires rather
    # than leaving a frozen status that reads as current.
    await client.expire(KEY, ttl_seconds)


async def read(client: Redis) -> StreamStatus | None:
    """Read the published status, or None if the streamer has published none.

    None is "no streamer has spoken", which is not the same as "a streamer
    reporting zeros". The probe and /metrics treat them differently.
    """
    stored = await client.hgetall(KEY)
    if not stored:
        return None
    last_tick_ms = stored.get("last_tick_at_ms")
    return StreamStatus(
        source=stored.get("source", "unknown"),
        expects_ticks=stored.get("expects_ticks") == "1",
        started_at=from_epoch_ms(int(stored["started_at_ms"])),
        last_tick_at=from_epoch_ms(int(last_tick_ms)) if last_tick_ms else None,
        accepted=int(stored.get("accepted", 0)),
        rejected=int(stored.get("rejected", 0)),
        late=int(stored.get("late", 0)),
        unknown_instrument=int(stored.get("unknown_instrument", 0)),
        future_dated=int(stored.get("future_dated", 0)),
        bars_written=int(stored.get("bars_written", 0)),
    )


def tick_fault(status: StreamStatus, now: datetime, max_age_seconds: int) -> str | None:
    """Reason the feed is unhealthy, or None if it is fine or unjudgeable.

    Pure so the branch table can be unit-tested without Redis. The three ways
    this returns None are all "no fault", but for different reasons, and
    conflating them is the mistake this function exists to prevent:
    the source makes no continuity promise; not enough time has passed to
    judge; ticks are arriving.
    """
    if not status.expects_ticks:
        return None
    if (now - status.started_at).total_seconds() <= max_age_seconds:
        return None
    if status.last_tick_at is None:
        return f"source {status.source} connected but has never delivered a tick"
    age = (now - status.last_tick_at).total_seconds()
    if age > max_age_seconds:
        return f"no tick for {age:.0f}s from {status.source}, limit {max_age_seconds}s"
    return None
