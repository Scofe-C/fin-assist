"""Instrument lookups.

Started as only what the streamer needs -- which ids exist, where they trade, and
which provider symbol maps to which id. `resolve_symbols` is the read side the
agent tools use, and it is a different question: the streamer asks about
*provider* symbols, a person asks about the symbol they would say out loud.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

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


@dataclass(frozen=True, slots=True)
class Instrument:
    """The identifying fields a tool result needs to name an instrument."""

    id: int
    display_symbol: str
    exchange: str
    currency: str
    asset_class: str
    name: str | None


async def resolve_symbols(
    conn: AsyncConnection, symbols: Sequence[str]
) -> dict[str, Instrument]:
    """Display symbol -> instrument, for active instruments only.

    Keyed by the symbol as stored, and matched case-insensitively, because a
    person types `aapl` and the table holds `AAPL`. The returned mapping uses the
    *requested* spelling as its key so a caller can report on exactly what it was
    asked about -- otherwise telling the user which of their symbols was not found
    means matching their input against our casing all over again.

    Symbols with no row are simply absent from the result. That is the caller's
    signal to report them as unresolved rather than to fail the whole call: one
    typo in a list of five should answer about the other four.
    """
    if not symbols:
        return {}

    wanted = {s.upper(): s for s in symbols}
    cur = await conn.execute(
        """
        SELECT id, display_symbol, exchange, currency, asset_class, name
        FROM instrument
        WHERE is_active AND upper(display_symbol) = ANY(%s)
        """,
        (list(wanted),),
    )
    found: dict[str, Instrument] = {}
    for row in await cur.fetchall():
        requested = wanted.get(row["display_symbol"].upper())
        if requested is None:
            continue
        found[requested] = Instrument(
            id=row["id"],
            display_symbol=row["display_symbol"],
            exchange=row["exchange"],
            currency=row["currency"],
            asset_class=row["asset_class"],
            name=row["name"],
        )
    return found


async def watchlist_for(conn: AsyncConnection, user_id: int) -> list[tuple[Instrument, str]]:
    """Every active watchlist instrument for one user, with its tier.

    Ordered by tier then symbol so two calls in one thread serialize identically;
    an unordered result would change the bytes of a cached tool result for no
    reason.
    """
    cur = await conn.execute(
        """
        SELECT i.id, i.display_symbol, i.exchange, i.currency, i.asset_class, i.name, w.tier
        FROM watchlist w
        JOIN instrument i ON i.id = w.instrument_id AND i.is_active
        WHERE w.user_id = %s
        ORDER BY w.tier, i.display_symbol
        """,
        (user_id,),
    )
    return [
        (
            Instrument(
                id=row["id"],
                display_symbol=row["display_symbol"],
                exchange=row["exchange"],
                currency=row["currency"],
                asset_class=row["asset_class"],
                name=row["name"],
            ),
            row["tier"],
        )
        for row in await cur.fetchall()
    ]
