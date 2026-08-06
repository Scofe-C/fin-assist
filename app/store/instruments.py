"""Instrument lookups needed by the ingest path.

Only what the streamer uses. The symbol-resolution side (instrument_alias,
provider_symbol -> instrument_id) belongs with the providers in Unit 4, where
the symbol formats are actually known.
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
