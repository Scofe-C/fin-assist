"""The instrument catalogue, and the vocabularies a form has to draw controls from.

One read, and it exists because Unit 39 gave this API a transaction write: a form that
posts an `instrument_id` needs somewhere to have got one from, and until now nothing
outside a migration had ever listed this table.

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

from app.api.deps import require_internal_token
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
