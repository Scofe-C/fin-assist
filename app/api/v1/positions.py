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

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from app.api.deps import require_internal_token
from app.domain.ledger import UnfoldableTxnError
from app.services.portfolio import (
    RANGES,
    SCOPE_UNAVAILABLE_KINDS,
    AccountOut,
    HoldingOut,
    PnlOut,
    PortfolioOut,
    TxnListOut,
    get_accounts,
    get_holding,
    get_holding_txns,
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
                "The window. `1W`, `1M`, `1Y` and `since` are computed from daily closes; "
                "`1D` from minute bars, and it answers `available: false` on the days no "
                "stored session covers every holding -- a refusal a backfill lifts. `1H` "
                "answers `intraday_hour` unconditionally, because an hour only means "
                "something for a market trading in it, and no collection fixes that. The "
                "frontend stopped offering `1H` in Unit 38; this endpoint still answers it."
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


# The path segment is a symbol rather than an id, because that is what a person says out
# loud and what a coverage banner links to. It is matched case-insensitively and the
# canonical spelling is echoed back, so `/v1/holdings/aapl` answers about `AAPL` and says so
# rather than reflecting the request.
_SYMBOL = Annotated[
    str,
    Path(
        min_length=1,
        max_length=32,
        description=(
            "The instrument's display symbol, matched case-insensitively. A symbol this "
            "deployment has never had answers 200 with `available: false` and "
            "`unknown_symbol`, not 404 -- see the endpoint's own note."
        ),
    ),
]


@router.get(
    "/holdings/{symbol}",
    summary="One holding's position facts, valued in the whole portfolio's terms",
    responses={
        422: {
            "description": (
                "The ledger holds a transaction kind with no folding rule, so the position "
                "cannot be computed without misstating it. `GET /v1/txn` still answers, and "
                "is where the offending row is visible"
            )
        }
    },
)
async def holding(
    symbol: _SYMBOL,
    account: Annotated[
        int | None,
        Query(ge=1, description="Scope to one account. Omitted folds each and sums."),
    ] = None,
) -> HoldingOut:
    """The facts `page-holding-detail.md` puts above the fold, for one instrument.

    ## An unknown symbol is a 200 with a token, not a 404 with a sentence

    Two things make that the right answer rather than the convenient one. The page has to
    distinguish *never existed* from *not held in this account*, and a 404 carrying that
    distinction only in `detail` would put the frontend on backend prose -- forbidden
    outright, and prose that is English in a Chinese UI besides. And `check_openapi_drift`
    guards what a handler **declares**: a refusal that lives in a `problem+json` body is
    absent from `openapi.json`, so `openapi-typescript` hands the BFF `unknown` for exactly
    the branch the page needs to be type-safe about. That is the defect 7a's run-fetch
    endpoint shipped and Unit 7b-2 closed, and re-opening it here for the sake of a status
    code would be a poor trade.

    The page still renders a not-found state. It just chooses which one from
    `unavailable_kind`, whose members are `SCOPE_UNAVAILABLE_KINDS` -- the same two tokens
    `GET /v1/pnl?symbol=` already answers with, because "no such instrument" is one fact
    however many endpoints are asked it.

    ## The figures are the portfolio's, not a per-holding recomputation

    `weight` and `cost_share` are shares of portfolio-wide denominators, so this row is
    picked out of the same valuation `/v1/positions` serves rather than computed alone --
    otherwise both would read as 100% here and as their true fraction there, which is two
    numbers from two computations disagreeing about one holding.
    """
    async with get_pool().connection() as conn:
        try:
            result = await get_holding(
                conn, get_client(), user_id=DEMO_USER, symbol=symbol, account_id=account
            )
        except UnfoldableTxnError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
            ) from exc
    return result.as_json()


@router.get(
    "/txn",
    summary="One instrument's ledger, newest first, with what the fold does to each row",
)
async def txns(
    symbol: Annotated[
        str,
        Query(
            min_length=1,
            max_length=32,
            description=(
                "The instrument to read the ledger of, matched case-insensitively. "
                "Required: there is no whole-ledger form of this endpoint, because "
                "`page-holding-detail.md` is its only consumer and an unbounded export is "
                "a different feature with a different size story."
            ),
        ),
    ],
    account: Annotated[
        int | None,
        Query(ge=1, description="Scope to one account. Omitted returns every account's rows."),
    ] = None,
) -> TxnListOut:
    """The append-only ledger for one instrument, as a reader sees it.

    **This endpoint cannot 422 and that is the requirement, not an omission.**
    `page-holding-detail.md`'s acceptance criterion 2 wants a `transfer_in` row shown as
    `no rule` on a page whose figures have been replaced by the fold failure -- so the read
    that displays the cause must not share a failure mode with the read that reports the
    symptom. It folds nothing and prices nothing, so there is nothing for it to refuse
    about except the subject.

    Every row is returned, including the three kinds with no folding rule and any reversing
    row. Hiding them would turn a loud "there is no rule for this" into a silently shorter
    history, and this table is the explanation the rest of the product points at.

    `fold_effect` is a closed token from `domain/ledger.FOLD_EFFECTS` and `stops_the_fold`
    is derived from it there. Two fields rather than a boolean because two independent
    things stop the fold: a kind with no rule, and a reversing row whose kind has one that
    must not be applied. A reader sent to check the transaction kind for the second cause
    would find nothing wrong with it.

    There is no `as_of` and no paging. The ledger is small by construction -- the demo
    user's is 34 rows across ten instruments -- and one instrument's slice of it is smaller
    still; a `limit` would be the first thing to make a reader wonder whether the history
    they are reading is complete, which is the question this page exists to answer.
    """
    async with get_pool().connection() as conn:
        result = await get_holding_txns(
            conn, user_id=DEMO_USER, symbol=symbol, account_id=account
        )
    return result.as_json()


# Re-exported for the same reason `KNOWN_RANGES` is: a test asserts the endpoints refuse
# with exactly the tokens the frontend has copy for, and two lists would drift silently --
# a kind with no message renders as a sentence nobody wrote.
KNOWN_SCOPE_REFUSALS = SCOPE_UNAVAILABLE_KINDS
