"""Instrument lookups needed by the ingest path.

Only what the streamer uses: which instrument ids exist and where they trade,
and which provider symbol maps to which id.
"""

from __future__ import annotations

from psycopg import AsyncConnection


async def active_exchanges(conn: AsyncConnection) -> dict[int, str]:
    """instrument_id -> exchange, for active instruments only.

    The streamer needs this for two things: deciding a tick's last-price TTL
    from the exchange's staleness threshold, and knowing which instrument ids
    exist at all.

    The second matters more than it looks. minute_bar has a foreign key to
    instrument, so one tick carrying an unknown id would fail the entire flush
    batch -- and the flush retries, so it would fail it again, forever, taking
    every legitimate bar in the batch down with it each time. One poison tick
    would stop all bar writing. Filtering on a known-id set turns that into a
    counted rejection.
    """
    cur = await conn.execute("SELECT id, exchange FROM instrument WHERE is_active")
    return {row["id"]: row["exchange"] for row in await cur.fetchall()}


async def aliases_for(conn: AsyncConnection, src: str) -> dict[str, int]:
    """provider_symbol -> instrument_id, for one provider, active only.

    This table is also the subscription list: the streamer asks what it has
    aliases for and subscribes to exactly that. Deriving the two from one place
    means a symbol cannot be subscribed but unmapped -- which would arrive as a
    stream of ticks counted as unknown instruments, indistinguishable from a
    misconfigured feed.

    Inactive instruments are excluded here rather than filtered later, so
    deactivating an instrument stops the subscription rather than paying for a
    feed nobody reads.
    """
    cur = await conn.execute(
        """
        SELECT a.provider_symbol, a.instrument_id
        FROM instrument_alias a
        JOIN instrument i ON i.id = a.instrument_id
        WHERE a.src = %s AND i.is_active
        """,
        (src,),
    )
    return {row["provider_symbol"]: row["instrument_id"] for row in await cur.fetchall()}
