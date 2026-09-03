"""The instrument catalogue, the venues it can grow on, and the write that grows it.

Two reads and one write. A form that posts an `instrument_id` needs somewhere to have
got one from, and every `instrument` row before this arrived through a migration.

Its own module rather than part of `positions.py`, whose five routes are one resource
read five ways: a catalogue is not scoped to a user, is not folded, has no `as_of` and
shares no type with anything there.

**Two wire values besides the instruments.** `kinds` is `domain/ledger.ENTERABLE_KINDS`,
narrower than the column's CHECK by exactly the one kind `fold_positions` refuses -- a
frontend list that drifted from it would offer a control whose successful use breaks the
holdings page, a correct write and a broken product that no gate would catch. And
`today` is the *user's* today, which a browser cannot compute: it knows the device's
timezone while `app_user.timezone` is a stored setting that may differ, and a
client-side `max` disagreeing with the server's `future_trade_date` refusal is worse
than no bound.

**`DEMO_USER`.** The least sensitive resource here still takes the constant, because
`today` is per-user and the moment a route accepts a user id the boundary is a parameter
for every field it returns.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_internal_token
from app.services.instruments import (
    AliasConflict,
    InstrumentDeactivateOut,
    InstrumentWriteOut,
    VenuesOut,
    create_instrument,
    deactivate_instrument,
    list_venues,
)
from app.services.ledger import InstrumentsOut, list_instruments
from app.store.db import get_pool

router = APIRouter(
    prefix="/v1", tags=["instruments"], dependencies=[Depends(require_internal_token)]
)

# Seeded by migration 012. See the data boundary above.
DEMO_USER = 1

# The instrument's own id, not its symbol. A symbol needs a venue to identify a row and
# this route takes one path segment; the create answers with the id it made, so a caller
# that just added something has it, and `GET /v1/instruments` carries it for the rest.
_INSTRUMENT_ID = Path(description="The instrument's id, as `GET /v1/instruments` gives it.", ge=1)


@router.get("/instruments", summary="Every active instrument, and what a form may enter")
async def instruments() -> InstrumentsOut:
    """The catalogue a transaction form renders its selector from.

    Unpaged and unfiltered. Sixteen rows today and every one of them is an instrument
    somebody may transact in, so a search parameter would be a control with nothing to
    narrow -- and the moment it stops being sixteen, the right answer is a search
    endpoint with its own shape rather than an optional `q` bolted onto this one.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await list_instruments(conn, user_id=DEMO_USER)


@router.get("/venues", summary="Every market this build can create an instrument on")
async def venues() -> VenuesOut:
    """The venue table, which is a property of the build rather than of the database.

    Its own route rather than a field on `/v1/instruments`: a catalogue of instruments
    and a catalogue of admissible markets are different resources, and adding it there
    would change a shipped shape for a payload nothing on that page reads.

    No database at all, so it cannot fail the way a read does. What it can be is
    *wrong*, which is what `tests/unit/test_venues.py` is for: every venue needs a
    staleness threshold, calendar coverage, and a provider name this build recognises.
    """
    return list_venues()


class InstrumentBody(BaseModel):
    """One instrument to create.

    **No `src` and no `provider_symbol`**, both derived from the venue by
    `domain/venues.aliases_for`: a caller able to name a source is a caller able to
    contradict the venue, and the row would be aliased to a feed that does not carry it,
    which nothing downstream can detect.

    **`currency` is a field**, and that asymmetry is the interesting one. US venues quote
    in USD with nothing to choose, while `CRYPTO` carries `BTCUSDT` in USD and `BTCEUR`
    in EUR on one venue and one feed, so the quote asset is a property of the pair. The
    venue's `currencies` bound it to a closed set, making a wrong answer reachable but
    never silent.

    `streamed` defaults to true and is not a downgrade path: a create asking for a live
    feed that cannot be had is refused rather than quietly given bars only. It exists for
    a benchmark, which wants a history and not a tick.

    `extra="forbid"`: a body is a contract between a deployed frontend and a deployed
    API, and a silently ignored field is a setting somebody believes they chose.
    """

    model_config = ConfigDict(extra="forbid")

    exchange: str = Field(
        max_length=16, description="One of the venues /v1/venues reports as admissible."
    )
    display_symbol: str = Field(
        min_length=1,
        max_length=32,
        pattern=r"^[A-Z0-9.:-]+$",
        description=(
            "The symbol as a person would say it, which is also the provider symbol "
            "on both of the venue's sources. Uppercase: the table stores it that way "
            "and `resolve_symbols` matches case-insensitively against it."
        ),
    )
    asset_class: str = Field(max_length=16, description="One of the venue's own asset classes.")
    currency: str = Field(
        pattern=r"^[A-Z]{3}$",
        description="One of the venue's own currencies. Not derivable on CRYPTO.",
    )
    name: str | None = Field(default=None, max_length=200)
    streamed: bool = Field(
        default=True,
        description=(
            "Grant a live tick alias as well as the bar alias. False is bars only, "
            "which is what a benchmark wants."
        ),
    )


@router.post("/instruments", summary="Create an instrument the seed never had")
async def add_instrument(body: InstrumentBody) -> InstrumentWriteOut:
    """Create one instrument, with its aliases and its history backfill.

    Eight outcomes, all of them a 200 with a token; only a malformed *shape* is a 422.
    "No provider serves that venue" is an answer and a broken client is not.

    `AliasConflict` is caught here rather than returned by the service, and the
    difference is the transaction: by the time an alias can collide the instrument row is
    already written, so a returned refusal would commit an instrument with a missing
    source -- priced by nothing, created by a call that said it had refused. Raising
    rolls the whole thing back and this turns it into the same 200 with a token.
    """
    try:
        async with get_pool().connection() as conn:
            return await create_instrument(
                conn,
                exchange=body.exchange,
                display_symbol=body.display_symbol,
                asset_class=body.asset_class,
                currency=body.currency,
                name=body.name,
                streamed=body.streamed,
            )
    except AliasConflict as conflict:
        return {
            "outcome": conflict.outcome,
            "instrument_id": None,
            "backfill_enqueued": False,
            "streamed": False,
            "live_after_restart": False,
        }


@router.post(
    "/instruments/{instrument_id}/deactivate",
    summary="Stop fetching this instrument, keeping every position it is in",
)
async def deactivate(instrument_id: Annotated[int, _INSTRUMENT_ID]) -> InstrumentDeactivateOut:
    """Switch it off, or say why not. Three outcomes, and none is a 404.

    A 200 with a token like every other write here: an id that names nothing answers
    `unknown_instrument`, because a page has a sentence for that and no sentence for a
    status code.

    **This is not a delete and there is no delete.** `txn`, `daily_bar`, `minute_bar`,
    `watchlist` and `alert_rule` all reference the row, and a position in a delisted
    instrument is still a position -- the holdings page keeps rendering it. What stops is
    fetching: the streamer drops it from its subscription list at the next reconnect, the
    nightly poller drops it immediately, and its currency leaves the FX pairs if it was
    the last one in it. Intent rather than fact, the distinction closing an account draws.

    Alert rules on it keep being evaluated and are refused as `instrument_inactive`, with
    the reason on the page. Dropping them from the fan-out would freeze their state
    machines silently, and a rule that never fires must not look like one being watched.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await deactivate_instrument(conn, instrument_id=instrument_id)
