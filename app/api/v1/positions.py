"""What the demo user holds, and what it is worth.

The first read-only `/v1` resource. Unit 8 built `services/portfolio.get_portfolio`
and deliberately did not expose it, on the grounds that an endpoint whose wire shape
nothing types is a contract with no reader -- so it lands here, with the page that
renders it.

## Why the return type is `PortfolioOut` and not `dict`

`check_openapi_drift.py` guards `openapi.json` against the code, and
`check_api_types_drift.py` guards `frontend/lib/api-types.ts` against that. Both
pass for a handler annotated `-> dict`: the schema is then an untyped object,
`openapi-typescript` emits `unknown`, and the board would be typed against nothing
while every gate stayed green. That is what 7a hit on the run-fetch endpoint and
what the `TypedDict` in `services/portfolio.py` exists to close.

## The refusals

Two, and neither is a 500.

`UnfoldableTxnError` means the ledger holds a transaction kind with no folding rule
-- `fee`, `transfer_in`, `transfer_out`, or a reversing row. `domain/ledger` raises
rather than skipping because a skipped `transfer_in` understates a holding, and this
endpoint turns that into a 422 naming the kind. An operator can act on that; a 500
sends them to the logs to find the same sentence.

There is no `as_of` query parameter. `get_portfolio` accepts one and it bounds the
*ledger* only, so a past date returns a past holding at today's price -- a real
answer to a question nobody asked. The tool layer already refuses the argument for
this reason, and an endpoint that accepted it would quietly mean something else.

## The data boundary

`DEMO_USER` and nothing else, the same rule as `chat.py`: holdings are exactly what
the free-tier product boundary is about, and a `user_id` parameter -- query, header
or body -- is the one change that would remove it while looking like a feature. A
gate test asserts this module does not grow one.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import require_internal_token
from app.domain.ledger import UnfoldableTxnError
from app.services.portfolio import (
    RANGES,
    AccountOut,
    PnlOut,
    PortfolioOut,
    get_accounts,
    get_period_pnl,
    get_portfolio,
)
from app.store.db import get_pool
from app.store.redis import get_client

router = APIRouter(prefix="/v1", tags=["portfolio"], dependencies=[Depends(require_internal_token)])

# Seeded by migration 012, and the only user this endpoint may answer for. See the
# data boundary above.
DEMO_USER = 1


@router.get(
    "/positions",
    summary="Current holdings, valued at the last price available",
    responses={
        422: {
            "description": (
                "The ledger holds a transaction kind with no folding rule, so the "
                "portfolio cannot be computed without misstating it"
            )
        }
    },
)
async def positions(
    account: Annotated[
        int | None,
        Query(
            ge=1,
            description=(
                "Scope to one account. Omitted means every account, which folds each "
                "account separately and sums rather than folding the whole ledger at "
                "once -- average cost belongs to the account holding the shares."
            ),
        ),
    ] = None,
) -> PortfolioOut:
    """Fold the ledger, price it, and report what could not be priced.

    Every money field is a string and anything that could not be computed is null --
    never zero. `total_value` is null unless *every* position was priced, and the
    page renders a banner plus the per-row values rather than a partial sum.

    `account` is validated as `>= 1` and is otherwise **not** checked for existence,
    which is deliberate: an id belonging to nobody selects no transactions and the
    answer is an empty portfolio. That is the truthful reply -- there really is nothing
    held under that scope -- and a 404 would require this endpoint to read the account
    table to say the same thing. An id belonging to *another user* is filtered by
    `user_id` in the same statement, so it cannot leak a holding.
    """
    async with get_pool().connection() as conn:
        try:
            result = await get_portfolio(
                conn, get_client(), user_id=DEMO_USER, account_id=account
            )
        except UnfoldableTxnError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
    return result.as_json()


@router.get("/accounts", summary="The accounts a portfolio can be scoped to")
async def accounts() -> list[AccountOut]:
    """Every active account, for the scope switcher.

    Deliberately carries no figures. A switcher that had to wait for pricing would be
    unusable in exactly the states somebody reaches for it -- a feed down, or a 422 over
    an unfoldable transaction they are trying to locate.

    A list rather than an object with a `accounts` key, because there is nothing else to
    say about the collection. `data_quality` has no meaning here: an account either
    exists or does not, and there is no price to be missing.
    """
    async with get_pool().connection() as conn:
        return await get_accounts(conn, user_id=DEMO_USER)


@router.get(
    "/pnl",
    summary="Unrealised P&L per day over a window, and each holding's contribution",
    responses={
        422: {
            "description": (
                "The ledger holds a transaction kind with no folding rule, so the series "
                "cannot be computed without misstating it"
            )
        }
    },
)
async def pnl(
    range: Annotated[  # noqa: A002  the query parameter's name is the product's word
        str,
        Query(
            description=(
                "The window. `1W`, `1M`, `1Y` and `since` are computed from daily closes. "
                "`1H` and `1D` answer `available: false`, and with **different** kinds: "
                "`1D` needs minute bars that are obtainable and not collected, while `1H` "
                "needs a market trading in the hour and is refused by design."
            ),
        ),
    ] = "1M",
    account: Annotated[
        int | None,
        Query(ge=1, description="Scope to one account. Omitted folds each and sums."),
    ] = None,
    symbol: Annotated[
        str | None,
        Query(
            max_length=32,
            description=(
                "Narrow the series to one instrument, by display symbol, matched "
                "case-insensitively. Omitted is the whole portfolio. Unlike `range`, an "
                "unknown value is **not** ignored: it answers `available: false` with "
                "`unknown_symbol` or `not_held_in_scope`, because a scope is what the "
                "figures are about rather than a preference about how to show them."
            ),
        ),
    ] = None,
) -> PnlOut:
    """One calculation, two renderings: the baseline series and the contribution bars.

    **An unavailable range is a 200, not a 4xx.** `1H` is a legitimate thing to ask for and
    the answer is that this deployment cannot compute it yet; `available: false` plus a
    reason lets the control that was pressed report why, which is what
    `SegmentedControl`'s dashed segment is for. A 400 would make a client guess whether it
    had sent a bad request or met a limitation, and an unknown range name answers the same
    way for the same reason -- with a message naming the ranges that do exist.

    A day inside the window that could not be stated produces **no point** and is counted
    in `withheld_days`, with the symbols responsible in `incomplete`. Plotting the rest
    would draw a line that dips wherever a history begins, which reads as a loss.

    The window ends at the last settled session rather than at now, because every point is
    a close and today's live price is a different kind of figure. The KPI row is where that
    one belongs.
    """
    async with get_pool().connection() as conn:
        try:
            result = await get_period_pnl(
                conn,
                user_id=DEMO_USER,
                account_id=account,
                range_name=range,
                symbol=symbol,
            )
        except UnfoldableTxnError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
    return result.as_json()


# Re-exported so a test can assert the endpoint offers exactly the ranges the service
# knows. Two lists would drift, and the drift is silent: a control rendered for a range
# the service refuses looks like a broken chart rather than a missing feature.
KNOWN_RANGES = RANGES
