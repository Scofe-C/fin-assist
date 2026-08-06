"""Redis client factory.

The three Redis safety clauses (Block 01 section 4) live above this file --
this module is only the connection layer, and the real last-price contract
lands in Unit 3:

  1. Single writer: only streamer writes lp:*; every other process reads.
  2. Redis is the only last-price source. Postgres does not store last price.
  3. A cold start is INSUFFICIENT_DATA, not 0. There is no persistence, so
     every key is gone after a restart.

The Lua CAS upsert for lp:{instrument_id} also lands in Unit 3.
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
    """Close and discard the client.

    aclose() can itself raise when the connection is already broken -- but this
    is the cleanup path, and a failure here must not mask the real error or
    block reconnection. So it is swallowed.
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
        raise RuntimeError("redis client is not open; await open_client() first")
    return _client
