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


async def active_currencies(conn: AsyncConnection) -> set[str]:
    """Every currency an active instrument prices in.

    What the FX poller needs: one call per foreign currency, and the set of
    foreign currencies is a property of the instruments we hold, not a setting.
    """
    cur = await conn.execute("SELECT DISTINCT currency FROM instrument WHERE is_active")
    return {row["currency"] for row in await cur.fetchall()}


@dataclass(frozen=True, slots=True)
class Instrument:
    """The identifying fields a tool result needs to name an instrument."""

    id: int
    display_symbol: str
    exchange: str
    currency: str
    asset_class: str
    name: str | None


async def active_instruments(conn: AsyncConnection) -> list[Instrument]:
    """Every active instrument, ordered for a person to pick one out of a list.

    The fourth read of this table and the first that is neither a provider symbol nor a
    symbol somebody typed: it is the *catalogue*, and its caller is a selector that has
    to render every option before anything has been chosen.

    Ordered by symbol rather than by id so the control does not reshuffle when an
    instrument is added -- the same rule `ledger.accounts_for` follows for the account
    switcher, and the same reason `watchlist_for` orders at all.

    `is_active` filters, unlike `by_ids`. That exception is about the ledger, where a
    position in a delisted instrument is still a position; this read starts from a form,
    and offering a delisted instrument as something to buy would be offering a control
    whose result nothing can price.
    """
    cur = await conn.execute(
        """
        SELECT id, display_symbol, exchange, currency, asset_class, name
        FROM instrument
        WHERE is_active
        ORDER BY display_symbol
        """
    )
    return [
        Instrument(
            id=row["id"],
            display_symbol=row["display_symbol"],
            exchange=row["exchange"],
            currency=row["currency"].strip(),
            asset_class=row["asset_class"],
            name=row["name"],
        )
        for row in await cur.fetchall()
    ]


async def resolve_symbols(conn: AsyncConnection, symbols: Sequence[str]) -> dict[str, Instrument]:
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


async def by_ids(conn: AsyncConnection, instrument_ids: Sequence[int]) -> dict[int, Instrument]:
    """Instruments by id, **including inactive ones**.

    The one read here that does not filter on `is_active`, and the exception is
    the point. Every other caller starts from something a user typed or
    subscribed to, where an inactive instrument should not come back. This one
    starts from the ledger, and a position in a delisted instrument is still a
    position -- filtering it would drop a holding from a portfolio the
    transactions say is held, which is worse than showing something inactive.

    A missing id is simply absent, so the caller reports it rather than failing:
    `value_positions` renders that row unvalued with a reason naming the id,
    because a position for an instrument the table does not describe is a
    referential problem in our own data and someone has to be told which id.
    """
    if not instrument_ids:
        return {}
    cur = await conn.execute(
        """
        SELECT id, display_symbol, exchange, currency, asset_class, name
        FROM instrument
        WHERE id = ANY(%s)
        """,
        (list(instrument_ids),),
    )
    return {
        row["id"]: Instrument(
            id=row["id"],
            display_symbol=row["display_symbol"],
            exchange=row["exchange"],
            currency=row["currency"],
            asset_class=row["asset_class"],
            name=row["name"],
        )
        for row in await cur.fetchall()
    }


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
