"""Heartbeat writing and reading for long-running processes.

Redis key: hb:{role}[:{instance}] -> Hash {beat_at, pid}
  beat_at   RFC3339 UTC string. Everything is UTC and tz-aware.

In Unit 1 the streamer heartbeat only means "the loop is still turning". From
Unit 3 the streamer additionally tracks last_tick_age -- "connected but no tick
for 90 seconds" is a distinct failure mode from "the process is dead", and the
two must not share a representation.

ROLES is a tuple of *kinds*, not of processes, and stays two long however many
processes run. The streamer kind has more than one instance -- one per feed --
so its key carries a second component and the worker's does not. That asymmetry
is deliberate: `hb:worker` did not move, so nothing that watches it had to know
this changed, and the probe's argument stays the kind rather than becoming a
process name that a compose healthcheck would have to spell differently per
service. The instance itself is derived in health.stream_status.instance_of.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis

ROLES = ("streamer", "worker")

# The one kind that has instances. Named so that the branch deciding "does this
# role have an instance, and a stream status to go with it" is one symbol rather
# than a string literal repeated at each site -- it used to be compared against
# in probe.check, where a renamed role would have silently lost its tick check.
STREAMER = "streamer"


def key(role: str, instance: str | None = None) -> str:
    return f"hb:{role}" if instance is None else f"hb:{role}:{instance}"


async def beat(client: Redis, role: str, ttl_seconds: int, *, instance: str | None = None) -> None:
    now = datetime.now(UTC).isoformat()
    hb = key(role, instance)
    await client.hset(hb, mapping={"beat_at": now, "pid": str(os.getpid())})
    # TTL as a backstop: after kill -9 the key expires on its own, so the probe
    # sees a miss rather than a stale-but-present heartbeat.
    await client.expire(hb, ttl_seconds)


async def age(client: Redis, role: str, *, instance: str | None = None) -> timedelta | None:
    """Time since this process's last heartbeat, or None if there is no record.

    None and timedelta(0) are not the same thing: the first means "unknown",
    the second means "beat just now". Callers must treat them differently --
    absent and zero never share a representation.

    That rule now has a second level. With instances, None means "this instance
    has not beaten", which a caller must not widen into "the streamer is down":
    one silent feed beside a healthy one is a different fact from both processes
    being dead, and reading an absent instance as an absent kind loses it.
    """
    beat_at = await client.hget(key(role, instance), "beat_at")
    if beat_at is None:
        return None
    return datetime.now(UTC) - datetime.fromisoformat(beat_at)
