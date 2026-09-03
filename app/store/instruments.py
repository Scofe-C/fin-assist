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
    """The identifying fields a tool result needs to name an instrument.

    `is_active` is one of them since it gained a writer. It is carried rather than
    filtered on wherever the caller is describing something that exists -- a position, a
    holding page, a quote -- because switching an instrument off says we stop *fetching*
    it, not that it stops being the thing the ledger is about. Only the reads that decide
    what to fetch, subscribe to or offer for sale still filter.
    """

    id: int
    display_symbol: str
    exchange: str
    currency: str
    asset_class: str
    name: str | None
    is_active: bool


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
        SELECT id, display_symbol, exchange, currency, asset_class, name, is_active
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
            is_active=row["is_active"],
        )
        for row in await cur.fetchall()
    ]


async def resolve_symbols(conn: AsyncConnection, symbols: Sequence[str]) -> dict[str, Instrument]:
    """Display symbol -> instrument, active or not.

    **It filtered on `is_active` until that flag gained a writer, and that would have
    become a defect the moment it did.** Three endpoints resolve a URL segment through
    this -- the holding page, the P&L scope and the price series -- and a filter here
    makes all three answer `unknown_symbol`, "an instrument this deployment has never
    had", about an instrument somebody is still holding. Worse, `/holdings` goes on
    listing the position and linking to it, so the row would be a link to a page denying
    the thing it came from exists. A row that navigates somewhere may only do so if the
    destination exists.

    So activity is carried on the row and the caller decides. The reads that genuinely
    mean "what do we fetch" -- `aliases_for`, `active_instruments`, `active_currencies`,
    `active_exchanges` -- still filter, because that is a different question.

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
        SELECT id, display_symbol, exchange, currency, asset_class, name, is_active
        FROM instrument
        WHERE upper(display_symbol) = ANY(%s)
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
            is_active=row["is_active"],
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
        SELECT id, display_symbol, exchange, currency, asset_class, name, is_active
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
            is_active=row["is_active"],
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
        SELECT i.id, i.display_symbol, i.exchange, i.currency, i.asset_class, i.name,
               i.is_active, w.tier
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
                is_active=row["is_active"],
            ),
            row["tier"],
        )
        for row in await cur.fetchall()
    ]


async def insert_instrument(
    conn: AsyncConnection,
    *,
    asset_class: str,
    exchange: str,
    display_symbol: str,
    currency: str,
    name: str | None,
) -> int | None:
    """Create one instrument. Returns its id, or **None if it was already there**.

    Same discipline as `ledger.insert_txn` and for the same reason: "created" and
    "already existed" are two things that happened, and the caller has to act on the
    difference rather than on the row existing afterwards. Here the consequence is
    concrete -- a create that made a row schedules a backfill and one that did not must
    not, because the instrument it collided with has a history and a nightly poll of its
    own.

    `ON CONFLICT (exchange, display_symbol)` is the table's own unique constraint, which
    is also the right identity: `AAPL` on XNAS and a hypothetical `AAPL` elsewhere are
    different instruments, and the symbol alone is not unique across venues.

    The id comes from the serial rather than being chosen. Every seed migration sets `id`
    explicitly and then calls `setval`, which is consistent with this today -- and a
    *later* migration seeding explicit ids after runtime rows exist would collide, so a
    new seed has to start above `max(id)` rather than at a number somebody picked.
    """
    cur = await conn.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (exchange, display_symbol) DO NOTHING
        RETURNING id
        """,
        (asset_class, exchange, display_symbol, currency, name),
    )
    row = await cur.fetchone()
    return None if row is None else row["id"]


async def instrument_id_for(
    conn: AsyncConnection, *, exchange: str, display_symbol: str
) -> int | None:
    """The id of the instrument that owns this (venue, symbol) pair, active or not.

    What a create reads after a conflict. `is_active` is deliberately not filtered: the
    unique constraint does not filter it either, so a deactivated instrument still owns
    its pair and answering `None` would send a caller to create a row that cannot be
    created.
    """
    cur = await conn.execute(
        "SELECT id FROM instrument WHERE exchange = %s AND display_symbol = %s",
        (exchange, display_symbol),
    )
    row = await cur.fetchone()
    return None if row is None else row["id"]


async def instrument_state(
    conn: AsyncConnection, *, instrument_id: int
) -> tuple[str, bool] | None:
    """One instrument's symbol and whether it is switched on, or None if there is no row.

    The read half of a deactivation, which is a read then a write for
    `services/accounts.deactivate`'s reason: one conditional `UPDATE` returning zero rows
    cannot say whether the id was wrong or the instrument was already off, and those are
    two different sentences.

    `is_active` is not filtered here, obviously, since it is the answer.
    """
    cur = await conn.execute(
        "SELECT display_symbol, is_active FROM instrument WHERE id = %s", (instrument_id,)
    )
    row = await cur.fetchone()
    return None if row is None else (row["display_symbol"], row["is_active"])


async def deactivate_instrument(conn: AsyncConnection, *, instrument_id: int) -> bool:
    """Switch one instrument off. True if this statement is what switched it.

    The first writer `instrument.is_active` has ever had. Ten reads have filtered on it
    since migration 002 and nothing could set it, so every one of those filters was
    dead in one direction.

    Conditional on `is_active`, so a second concurrent request answers False rather than
    reporting that it did something -- `deactivate_account`'s shape, and the same reason:
    the race resolves to the sentence the pre-check would have produced.

    Deliberately **not** a delete, and not cascading anywhere. `txn`, `daily_bar`,
    `minute_bar`, `watchlist` and `alert_rule` all keep pointing at it, because a
    position in a delisted instrument is still a position and the ledger it came from
    does not change. What changes is what gets fetched, which is intent rather than fact
    -- the same distinction closing an account draws.
    """
    cur = await conn.execute(
        "UPDATE instrument SET is_active = false WHERE id = %s AND is_active RETURNING id",
        (instrument_id,),
    )
    return await cur.fetchone() is not None


async def insert_alias(
    conn: AsyncConnection, *, src: str, provider_symbol: str, instrument_id: int
) -> bool:
    """Point one provider symbol at one instrument. False if that pair was already taken.

    The primary key is `(src, provider_symbol)`, so a conflict means **another
    instrument** already answers to this symbol on this feed -- and silently doing
    nothing would leave the new instrument with no source on that side, priced by
    nothing, with the create reporting success. The caller has to see it.
    """
    cur = await conn.execute(
        """
        INSERT INTO instrument_alias (src, provider_symbol, instrument_id)
        VALUES (%s, %s, %s)
        ON CONFLICT (src, provider_symbol) DO NOTHING
        RETURNING instrument_id
        """,
        (src, provider_symbol, instrument_id),
    )
    return await cur.fetchone() is not None


async def alias_count(conn: AsyncConnection, src: str) -> int:
    """How many **active** instruments this source is subscribed to.

    Active only, and it has to match `aliases_for` exactly: that is the function the
    streamer builds its subscription list from, so a count over every row would refuse a
    create because of symbols the feed is not actually paying for. Two readings of "how
    many symbols am I subscribed to" is the whole failure this guards against, arriving
    inside the guard.
    """
    cur = await conn.execute(
        """
        SELECT count(*) AS n
        FROM instrument_alias a
        JOIN instrument i ON i.id = a.instrument_id
        WHERE a.src = %s AND i.is_active
        """,
        (src,),
    )
    row = await cur.fetchone()
    return 0 if row is None else row["n"]


async def stream_srcs_for(
    conn: AsyncConnection, instrument_id: int, stream_srcs: Sequence[str]
) -> list[str]:
    """Which tick feeds already claim this instrument.

    The runtime half of `tests/contract/test_instrument_aliases`'s premise. That test
    reads the **seed migrations** and its docstring explains why it must keep doing so --
    hand-inserting an overlapping row is the documented way to exercise Finnhub out of
    hours, and a test that reddens during a recommended procedure gets deleted. So this is
    a second check at a second door rather than a relocation of that one.

    What two feeds over one instrument costs is not a crash: `bars.upsert_minute_bars` is
    a column-wise merge, so `volume` and `tick_count` from two providers reporting the same
    trades are **added** and `src` names whichever wrote last. The row describes neither
    feed and nothing goes red.
    """
    if not stream_srcs:
        return []
    cur = await conn.execute(
        "SELECT src FROM instrument_alias WHERE instrument_id = %s AND src = ANY(%s) ORDER BY src",
        (instrument_id, list(stream_srcs)),
    )
    return [row["src"] for row in await cur.fetchall()]
