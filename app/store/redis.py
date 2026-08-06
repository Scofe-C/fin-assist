"""Redis 客户端工厂。

Redis 的三条安全条款（01-infra-scheduling.md §4），本文件只是连接层，
真正的 last-price 契约在 Unit 3：
  1. 单写者：只有 streamer 写 lp:*，其余进程只读
  2. Redis 是唯一 last-price 源，Postgres 不存 last-price
  3. 冷启动 = INSUFFICIENT_DATA，不是 0（无持久化，重启后 key 全空）

lp:{instrument_id} 的 Lua CAS upsert 脚本同样在 Unit 3。
"""

from __future__ import annotations

from redis.asyncio import Redis

from app.settings import get_settings

_client: Redis | None = None


async def open_client() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(
            get_settings().redis_url,
            decode_responses=True,
            socket_connect_timeout=5,
            health_check_interval=30,
        )
        await _client.ping()
    return _client


async def close_client() -> None:
    """关闭并丢弃客户端。

    连接已经坏掉时 aclose() 自己也可能抛——但这里是**清理路径**，
    清理失败不该盖住真正的故障原因，也不该阻止重连。所以吞掉并继续。
    """
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:  # noqa: BLE001
            pass
        _client = None


def get_client() -> Redis:
    if _client is None:
        raise RuntimeError("Redis 客户端尚未打开，先 await open_client()")
    return _client
