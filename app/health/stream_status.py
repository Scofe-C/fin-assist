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

One record per *instance*, because there is more than one streamer process. The
key carries the instance and the record does not, which is the same distinction
one level down: two publishers on one key overwrite each other's counters and
the last writer's `source` field wins, so a probe reads a healthy record written
by a process it was not asking about. `instance_of` is the only place a process
name is derived, and it derives it from STREAM_SOURCE rather than accepting one.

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

Splitting one streamer into one per feed does NOT close that gap, and it would be
easy to read it as having done so. The equities instance is now known to be
equities-only, which is closer -- but one connection still covers three exchanges
and this record still names none of them, so the missing input is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from redis.asyncio import Redis

from app.domain.ticks import from_epoch_ms, to_epoch_ms

# The instances a streamer process can be, which is exactly the values STREAM_SOURCE
# accepts. Written out here rather than read off `Settings` with `get_args`, so that
# `app.health` does not import `app.settings`; a test pins the two together, which is
# the seam where a fifth source would otherwise become an un-nameable instance.
INSTANCES: tuple[str, ...] = ("none", "replay", "finnhub", "binance")

KEY_PREFIX = "stream:status:"


def status_key(instance: str) -> str:
    return f"{KEY_PREFIX}{instance}"


def instance_of(source: str) -> str:
    """Which instance a process configured with this STREAM_SOURCE is.

    The identity function, and that is the design decision rather than an accident
    of it. A process's Redis keys are derived from the one setting that already
    decides which feed it opens, so there is no second field to contradict the
    first -- the alternative considered was a free-form STREAM_NAME, and
    STREAM_NAME=equities beside STREAM_SOURCE=finnhub is a lie nothing catches.
    This repo has already written that verdict once: `services/market.Quote.stale`
    and `.simulated` are derived rather than stored, because two fields that can
    disagree eventually do.

    What the derivation costs is worth stating, because it looks like a flaw and is
    the argument: STREAM_SOURCE=none on a live service renames its own keys, so its
    heartbeat goes absent and the probe says "no heartbeat recorded". A free-form
    name would have kept announcing `equities` over a feed that was never opened.

    So this returns its argument, and exists for the membership gate plus one
    documented place where the derivation is written down. Inlining it would break
    nothing except that.
    """
    if source not in INSTANCES:
        raise ValueError(
            f"STREAM_SOURCE={source!r} is not a stream instance; expected one of "
            f"{', '.join(INSTANCES)}"
        )
    return source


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


async def publish(client: Redis, status: StreamStatus, ttl_seconds: int, *, instance: str) -> None:
    """Write this instance's record. `instance` is required, and deliberately so.

    A default would be a second answer to "which process is this", and the whole
    point of `instance_of` is that there is one. See the module docstring.
    """
    key = status_key(instance)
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
    else:
        # Removed rather than left, and removed BEFORE the write.
        #
        # The field is only ever written when a tick exists, and nothing used to
        # delete it -- so a process that restarted and had not yet ticked inherited
        # its own pre-restart timestamp and read as a live feed. Masked until now by
        # the only continuous source declaring expects_ticks=False; Binance declares
        # True, so the mask is gone.
        #
        # The order is the whole of the atomicity story, because these are separate
        # round trips against a hash a reader takes in one HGETALL. Deleting first
        # means an interleaved read sees no tick beside the old counters, which
        # understates progress and is harmless. Writing first means it sees the new
        # counters beside a stale tick, which is exactly the lie being removed.
        await client.hdel(key, "last_tick_at_ms")
    await client.hset(key, mapping=mapping)
    # Same backstop as the heartbeat: after kill -9 the key expires rather
    # than leaving a frozen status that reads as current.
    await client.expire(key, ttl_seconds)


async def read(client: Redis, instance: str) -> StreamStatus | None:
    """Read one instance's published status, or None if it has published none.

    None is "this instance has not spoken", which is not the same as "a streamer
    reporting zeros" -- and, now that there is more than one, also not the same as
    "no streamer has spoken". The probe and /metrics treat them differently.
    """
    stored = await client.hgetall(status_key(instance))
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
