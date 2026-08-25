"""The instrument catalogue, the venues it can grow on, and the write that grows it.

Two reads and one write. The catalogue exists because Unit 39 gave this API a transaction
write: a form that posts an `instrument_id` needs somewhere to have got one from, and
until now nothing outside a migration had ever listed this table. Unit 40 adds the other
half -- every `instrument` row in this build arrived through a migration, so adding a
symbol meant editing code and running Alembic.

## Why this is not in `positions.py`

That module's own docstring says its five routes are "one resource read five ways" --
positions, accounts, pnl, one holding, one holding's ledger -- and that is what makes
`PortfolioOut` a shared shape rather than a coincidence. An instrument catalogue is not
that resource. It is not scoped to a user, it is not folded, it has no `as_of` and it
would share no type with anything there.

## What it carries besides the instruments

`kinds` and `today`. Both are wire values rather than literals in the component, and
each has a different reason.

`kinds` is `domain/ledger.ENTERABLE_KINDS`, which is narrower than the column's CHECK
by exactly the three kinds `fold_positions` refuses. A frontend list that drifted from
it would offer a control whose successful use breaks the holdings page -- the failure
would be a correct write and a broken product, which no gate would catch.

`today` is the user's own today, and the browser cannot compute it: the browser knows
the device's timezone and `app_user.timezone` is a stored setting that may differ. A
client-side `max` on the date input would disagree with the server's `future_trade_date`
refusal, and a control that refuses what it also permitted is worse than no bound.

## The data boundary

`DEMO_USER`, the same rule as everywhere else on this API. This resource is the least
sensitive one here -- the instrument table is a catalogue, not a portfolio -- and it
still takes the constant rather than a parameter, because the `today` field is per-user
and the moment a route accepts a user id the boundary is a parameter for every field it
returns.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_internal_token
from app.services.instruments import (
    AliasConflict,
    InstrumentWriteOut,
    VenuesOut,
    create_instrument,
    list_venues,
)
from app.services.ledger import InstrumentsOut, list_instruments
from app.store.db import get_pool

router = APIRouter(
    prefix="/v1", tags=["instruments"], dependencies=[Depends(require_internal_token)]
)

# Seeded by migration 012. See the data boundary above.
DEMO_USER = 1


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

    Its own route rather than a field on `/v1/instruments`, and the reason is the one
    that split this module off `positions.py`: a catalogue of instruments and a catalogue
    of admissible markets are different resources. The practical half is that adding it
    to the other response would change a shape shipped one gate earlier -- TypedDict,
    recursing key-set test, `openapi.json` and `api-types.ts` regenerated, two drift
    gates -- for a payload nothing on that page reads.

    No database at all, so it cannot fail the way a read does. What it can be is *wrong*,
    which is what `tests/unit/test_venues.py` is for: every venue here has to have a
    staleness threshold, calendar coverage, and a provider name this build recognises.
    """
    return list_venues()


class InstrumentBody(BaseModel):
    """One instrument to create.

    No `src` and no `provider_symbol`. Both are derived from the venue by
    `domain/venues.aliases_for`, because a caller able to name a source is a caller able
    to contradict the venue -- and the resulting row would be an instrument aliased to a
    feed that does not carry it, which nothing downstream can detect.

    `currency` **is** a field, and that asymmetry is the interesting one. US venues quote
    in USD and there is nothing to choose; `CRYPTO` carries `BTCUSDT` in USD and `BTCEUR`
    in EUR on one venue and one feed, so the quote asset is a property of the pair rather
    than of the market. The venue's `currencies` bound it to a closed set, which makes a
    wrong answer reachable but never silent.

    `streamed` defaults to true and is not a downgrade path: a create that asks for a
    live feed and cannot have one is refused rather than quietly given bars only. What it
    is for is the decision migration 025 made by hand for `SPY` -- a benchmark wants a
    history and not a tick.

    `extra="forbid"`, for the reason `TxnBody` and `PreferenceBody` both give: a body is a
    contract between a deployed frontend and a deployed API, and a silently ignored field
    is a setting somebody believes they chose.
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
    """The seventh write on this API, and the first that adds something to price.

    Eight outcomes and all of them 200 with a token; only a malformed *shape* is a 422.
    Same split this API has now drawn five times -- "no provider serves that venue" is an
    answer and a broken client is not.

    `AliasConflict` is caught here rather than returned by the service, and the difference
    is the transaction. By the time an alias can collide the instrument row is already
    written, so a returned refusal would commit an instrument with a missing source --
    priced by nothing, created by a call that said it had refused. Raising rolls the whole
    thing back and this turns it into the same 200 with a token, so the wire contract does
    not know the difference.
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
