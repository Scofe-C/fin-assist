"""What the demo user holds, what it is worth, and -- since Unit 39 -- how it changes.

The first read-only `/v1` resource. Unit 8 built `services/portfolio.get_portfolio`
and deliberately did not expose it, on the grounds that an endpoint whose wire shape
nothing types is a contract with no reader -- so it lands here, with the page that
renders it.

Six routes now, and the sixth is a **write**: `POST /v1/txn`, sharing a path with the
read of the same name. It is the first thing in this codebase outside a seed script to
append to `txn`, and it is on this module rather than beside the instrument catalogue
because what it changes is the resource these other five read. In an append-only ledger
there is no edit and no delete -- correcting a holding is writing another transaction,
which is what this endpoint does and the whole of what it does.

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

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_internal_token
from app.domain.ledger import UnfoldableTxnError
from app.services.accounts import (
    AccountsOut,
    AccountWriteOut,
    create_account,
    deactivate,
    list_accounts,
)
from app.services.ledger import TxnWriteOut, add_transaction, reverse_transaction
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
            result = await get_portfolio(conn, get_client(), user_id=DEMO_USER, account_id=account)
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
    "/accounts/all",
    summary="Every account, closed ones included, and what a form may enter",
)
async def all_accounts() -> AccountsOut:
    """The account panel's read, and it is a second endpoint rather than a flag.

    `GET /v1/accounts` above answers **which scopes may I look at** and filters closed
    accounts out. This answers **which accounts do I have** and must not: a panel that
    could not show a closed one would leave a mistaken closure with no way back, which
    is the question Unit 42 learned to ask before shipping a write -- what repairs a row
    this gets wrong.

    Two endpoints and not one boolean parameter, for the reason `store.all_accounts`
    gives: the two answers are not interchangeable, and a flag would make handing the
    wrong one to a scope switcher the shorter thing to write. The shapes differ as well
    -- this one carries the vocabularies a form has to draw controls from, and the
    switcher has no use for them.

    `kinds` and `currencies` travel rather than being literals in the component, the
    `choices` precedent from the preferences work: a hard-coded list in JSX goes stale
    the day the closed set moves, and the staleness is invisible because the form keeps
    rendering the wrong set.
    """
    async with get_pool().connection() as conn:
        return await list_accounts(conn, user_id=DEMO_USER)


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

    Every row is returned, including a `fee` -- the one kind with no folding rule -- and any
    reversing row. Hiding them would turn a loud "there is no rule for this" into a silently shorter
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
        result = await get_holding_txns(conn, user_id=DEMO_USER, symbol=symbol, account_id=account)
    return result.as_json()


# -- the write ------------------------------------------------------------------


_DECIMAL = r"^-?\d{1,24}(\.\d{1,18})?$"
# An id is opaque and is never arithmetic. Sent as digits rather than as a JSON
# number because the frontend may not call `Number()` outside `lib/money.ts` -- an
# eslint rule and a CI grep both say so, and the rule is not about money alone. The
# conversion happens once, here, where the value is about to become a bigint
# parameter.
_ID = r"^[0-9]{1,18}$"


class TxnBody(BaseModel):
    """One hand-entered transaction.

    ## Every amount is a string, and so is every id

    "Strings at every JSON boundary" is an invariant about what we *emit*, and this is
    the first body that has to receive one. A `Decimal`-annotated field would accept a
    JSON float and convert it, which is a float that touched money on its way in -- and
    it would do so silently, on a path no gate watches, because
    `check_no_float_money.py` reads our source rather than the wire. So the fields are
    `str` with a pattern and `Decimal` is applied once, in the route.

    The pattern bounds the length as well as the shape. Postgres' `numeric(38,18)` is
    the real limit; this refuses a thousand-digit body before any parsing rather than
    letting it reach a `Decimal` constructor.

    ## `quantity` is unsigned, and there is no field for the sign

    `sign_out` requires a negative quantity for a `sell`, and the negation is
    `domain/ledger.signed_quantity`'s. A body carrying a signed quantity would put the
    ledger's sign convention on the wire, where a client could disagree with it -- and
    the disagreement would pass every CHECK, because a `buy` of -5 is refused but a
    `sell` of -5 submitted as a `buy` is not.

    `extra="forbid"`, for the reason `PreferenceBody` gives: a body is a contract
    between a deployed frontend and a deployed API, and a silently ignored field is a
    transaction somebody believes they entered.
    """

    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(pattern=_ID, description="Which account the transaction happened in.")
    instrument_id: str = Field(
        pattern=_ID, description="The instrument, by id from /v1/instruments."
    )
    kind: str = Field(
        max_length=32,
        description=(
            "One of the kinds /v1/instruments reports as enterable. Narrower than the "
            "column's CHECK: `fee`, the one kind the fold has no rule for, is refused here."
        ),
    )
    trade_date: date = Field(description="The date of the trade, in the user's own timezone.")
    quantity: str = Field(
        default="0",
        pattern=_DECIMAL,
        description="Unsigned magnitude. The sign is applied by the ledger's own rule.",
    )
    price: str | None = Field(
        default=None,
        pattern=_DECIMAL,
        description="Trade price per unit; for a dividend, the cash paid per share.",
    )
    fee: str = Field(default="0", pattern=_DECIMAL, description="Commission or withholding.")
    split_ratio: str | None = Field(
        default=None, pattern=_DECIMAL, description="New shares per old share. Splits only."
    )
    external_id: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "The caller's own id for this entry, which is what makes the write "
            "idempotent. Generate it when the form is rendered, not when it is "
            "submitted, or a second press writes a second row."
        ),
    )
    note: str | None = Field(default=None, max_length=500)


@router.post("/txn", summary="Append one hand-entered transaction")
async def add_txn(body: TxnBody) -> TxnWriteOut:
    """The sixth write on this API, and the first one that changes what the user owns.

    ## A 200 with a token, on every refusal

    Ten outcomes, and eight of them are refusals a person has to be able to tell apart:
    a split with no ratio and a buy with no price are different mistakes and want
    different sentences. `check_openapi_drift` guards what a handler *declares*, so a
    branch answered with `problem+json` is absent from `openapi.json` and arrives at the
    BFF as `unknown` -- the same reason `/v1/holdings/{symbol}` and the ack both answer
    this way.

    Malformed *shape* is still a 422 and that split is deliberate. "3.7.2 is not a
    number" is a broken client; "a split needs a ratio" is a rule about ledgers. The
    first is FastAPI's to refuse and the second is `domain/ledger`'s.

    ## What is not here

    No `user_id`, ever -- `DEMO_USER`, like every other route in this module, and the
    temptation is stronger on a write than on a read. No delete, and no correction:
    `txn` is append-only, so a correction is a row of its own and it has its own route,
    `POST /v1/txn/reverse`. It is not a mode of this one, because none of the fields
    below are its caller's to supply -- every one of them is derived from the row being
    corrected.
    """
    async with get_pool().connection() as conn:
        return await add_transaction(
            conn,
            user_id=DEMO_USER,
            account_id=int(body.account_id),
            instrument_id=int(body.instrument_id),
            kind=body.kind,
            trade_date=body.trade_date,
            magnitude=Decimal(body.quantity),
            price=None if body.price is None else Decimal(body.price),
            fee=Decimal(body.fee),
            split_ratio=None if body.split_ratio is None else Decimal(body.split_ratio),
            external_id=body.external_id,
            note=body.note,
        )


class ReverseBody(BaseModel):
    """One correction, which is one id.

    ## Every other field is derived, and that is the security property

    A correction's kind, quantity, price, fee and ratio all come from
    `domain/ledger.mirror_of`, applied to the row being corrected. None of them is on this
    body, and adding one would let a caller claim to undo a purchase of ten shares while
    writing a row that undoes one -- accepted by every CHECK, invisible in every figure,
    because pair removal never reads either row's arithmetic. It is the same rule
    `POST /v1/instruments` follows in refusing a `src` on the body: a field the server can
    derive is a field a client can contradict.

    `txn_id` is digits in a string, like every other id on this API: the frontend may not
    call `Number()` outside `lib/money.ts`, and an id is opaque rather than arithmetic.

    `extra="forbid"`, so a body carrying `quantity` is a 422 rather than a silently
    ignored claim. That distinction is the whole of the paragraph above, and there is an
    adversarial test for it.
    """

    model_config = ConfigDict(extra="forbid")

    txn_id: str = Field(
        pattern=_ID, description="The row to correct, by id from GET /v1/txn."
    )
    note: str | None = Field(default=None, max_length=500)


@router.post("/txn/reverse", summary="Append the row that corrects another one")
async def reverse_txn(body: ReverseBody) -> TxnWriteOut:
    """The ninth write on this API, and the first one that takes something back.

    Seven outcomes, all of them a 200 with a token, and they are a **different closed
    set** from `POST /v1/txn`'s ten -- `services/ledger.REVERSE_OUTCOMES`. Two members
    overlap and the rest do not: refusing the kind somebody chose in a form and refusing
    the kind of a row already in the ledger are two sentences, and a shared set would make
    the frontend pick between them.

    The response type is `TxnWriteOut`, shared deliberately. "What happened, and the id if
    a row was written" is the same question here, and `txn_id` carries the **new** row --
    the correction -- rather than the one it corrects, which the caller already had.
    """
    async with get_pool().connection() as conn:
        return await reverse_transaction(
            conn, user_id=DEMO_USER, txn_id=int(body.txn_id), note=body.note
        )


class AccountBody(BaseModel):
    """One hand-created account.

    Three fields and no `is_active`. A create that could arrive already closed is a state
    with no reader and one more branch for every consumer to think about; closing is its
    own route because it is its own decision, with its own refusals. `extra="forbid"`, so
    a body carrying it is a 422 rather than a silently ignored claim.

    No idempotency key either, and the asymmetry with `TxnBody` is the point: two
    identical trades are two legitimate rows and only a key can tell a repeated
    submission from a second purchase, while an account's identity **is**
    `(user_id, name)` -- so the table is the deduplication and a second press answers
    `already_exists`. Adding a key here would be machinery guarding a property the schema
    already has, the same argument `POST /v1/instruments` makes.

    `name` is bounded here as well as in `domain/accounts`, and the two bounds mean
    different things: this one refuses a megabyte before any parsing, and
    `accounts.NAME_MAX` is the display rule a scope switcher can render. A body inside
    this bound and outside that one is a 200 with `invalid_name`.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=200,
        description=(
            "What to call it. Trimmed by the ledger's own rule, compared "
            "case-insensitively against the accounts you already have."
        ),
    )
    kind: str = Field(
        max_length=32,
        description="One of the kinds GET /v1/accounts/all reports. Mirrors the column's CHECK.",
    )
    base_currency: str = Field(
        max_length=3,
        description=(
            "What this account is denominated in -- not what the portfolio is reported "
            "in, which is a separate column. One of the currencies some venue admits."
        ),
    )


@router.post("/accounts", summary="Create an account the seed never had")
async def add_account(body: AccountBody) -> AccountWriteOut:
    """The ninth write on this API, and the first one on the ledger's other dimension.

    Five outcomes, all of them a 200 with a token, because a name that is too long and a
    name already taken are different mistakes and want different sentences.
    `check_openapi_drift` guards what a handler *declares*, so a branch answered with
    `problem+json` is absent from `openapi.json` and arrives at the BFF as `unknown`.

    Malformed *shape* is still a 422 and that split is deliberate, the same one
    `POST /v1/txn` draws: "name is 40 kilobytes" is a broken client, and "that name is
    taken" is a rule about accounts.
    """
    async with get_pool().connection() as conn:
        return await create_account(
            conn,
            user_id=DEMO_USER,
            name=body.name,
            kind=body.kind,
            base_currency=body.base_currency,
        )


@router.post("/accounts/{account_id}/deactivate", summary="Close one account")
async def deactivate_account(
    account_id: Annotated[
        int,
        Path(
            ge=1,
            description=(
                "The account to close. A surrogate id, so the read behind it is scoped "
                "to its owner in SQL -- and 'no such account' and 'not yours' are "
                "therefore one answer."
            ),
        ),
    ],
) -> AccountWriteOut:
    """The tenth write, and the first one that takes a capability away.

    ## Closing, not deleting, and not renaming

    The row keeps its id and every `txn` still points at it. `txns_by_account` has never
    filtered `is_active` and must not start, so a closed account keeps its history in
    every figure -- what changes is that the switcher stops offering it and the entry
    form stops accepting it. Intent, not fact, which is the distinction Block 02 already
    draws between a watchlist tier and a holding.

    `account` is **not** on ARCHITECTURE section 6's append-only list, which is what makes
    an `UPDATE` legitimate here while the `txn` table next door forbids one.
    `services/accounts.deactivate` says why the two tables answer differently.

    ## The id is in the path, and the scoping is not

    `POST /v1/preferences/{proposal_id}/decision` is the house style for an action on a
    surrogate id. What keeps it safe is not the path shape but
    `store/ledger.account_by_id`, whose `WHERE` carries the user -- so a caller trying
    somebody else's id gets `unknown_account` rather than a 404 that would confirm the
    row exists.
    """
    async with get_pool().connection() as conn:
        return await deactivate(conn, user_id=DEMO_USER, account_id=account_id)


# Re-exported for the same reason `KNOWN_RANGES` is: a test asserts the endpoints refuse
# with exactly the tokens the frontend has copy for, and two lists would drift silently --
# a kind with no message renders as a sentence nobody wrote.
KNOWN_SCOPE_REFUSALS = SCOPE_UNAVAILABLE_KINDS
