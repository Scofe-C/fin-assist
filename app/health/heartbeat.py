"""长驻进程的心跳写入与判读。

Redis key: hb:{role} → Hash {beat_at, pid}
  beat_at  RFC3339 UTC 字符串。全链路 UTC + tz-aware（CLAUDE.md Conventions）。

Unit 1 里 streamer 的心跳只代表「循环还在转」。Unit 3 起 streamer 会另外维护
last_tick_age——「连接活着但 90 秒没收到 tick」是一种独立故障态，
和「进程死了」必须分开表示（01-infra-scheduling.md §1）。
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
    # TTL 兜底：进程被 kill -9 后 key 自然消失，探针读到 miss 即判不健康
    await client.expire(key(role), ttl_seconds)


async def age(client: Redis, role: str) -> timedelta | None:
    """返回距上次心跳的时长；没有心跳记录时返回 None。

    None 与 timedelta(0) 不是一回事：前者是「不知道」，后者是「刚刚才跳过」。
    调用方必须分开处理（CLAUDE.md：缺失与零永不共用一个表示）。
    """
    beat_at = await client.hget(key(role), "beat_at")
    if beat_at is None:
        return None
    return datetime.now(UTC) - datetime.fromisoformat(beat_at)
