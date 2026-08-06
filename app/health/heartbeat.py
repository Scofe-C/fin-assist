"""Heartbeat writing and reading for long-running processes.

Redis key: hb:{role} -> Hash {beat_at, pid}
  beat_at   RFC3339 UTC string. Everything is UTC and tz-aware.

In Unit 1 the streamer heartbeat only means "the loop is still turning". From
Unit 3 the streamer additionally tracks last_tick_age -- "connected but no tick
for 90 seconds" is a distinct failure mode from "the process is dead", and the
two must not share a representation.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis

ROLES = ("streamer", "worker")


def key(role: str) -> str:
    return f"hb:{role}"


async def beat(client: Redis, role: str, ttl_seconds: int) -> None:
    now = datetime.now(UTC).isoformat()
    await client.hset(key(role), mapping={"beat_at": now, "pid": str(os.getpid())})
    # TTL as a backstop: after kill -9 the key expires on its own, so the probe
    # sees a miss rather than a stale-but-present heartbeat.
    await client.expire(key(role), ttl_seconds)


async def age(client: Redis, role: str) -> timedelta | None:
    """Time since the last heartbeat, or None if there is no record.

    None and timedelta(0) are not the same thing: the first means "unknown",
    the second means "beat just now". Callers must treat them differently --
    absent and zero never share a representation.
    """
    beat_at = await client.hget(key(role), "beat_at")
    if beat_at is None:
        return None
    return datetime.now(UTC) - datetime.fromisoformat(beat_at)
