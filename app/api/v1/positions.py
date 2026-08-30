"""What the demo user holds, what it is worth, and how it changes.

Six routes, of which one is a **write**: `POST /v1/txn`, sharing a path with the read
of the same name. It lives here rather than beside the instrument catalogue because
what it appends to is the resource the other five read, and in an append-only ledger
correcting a holding *is* writing another transaction.

**Every handler declares a `TypedDict` return type rather than `dict`.** Both drift
gates pass for `-> dict`: the schema is then an untyped object, `openapi-typescript`
emits `unknown`, and the board is typed against nothing while everything stays green.

**Two refusals, and neither is a 500.** `UnfoldableTxnError` becomes a 422 naming the
kind, because an operator can act on that and a 500 sends them to the logs for the same
sentence. And there is no `as_of` parameter: `get_portfolio` accepts one that bounds the
*ledger* only, so a past date would return a past holding at today's price.

**`DEMO_USER` and nothing else**, as in `chat.py`. Holdings are what the product's
model-data boundary is about, and a `user_id` parameter -- query, header or body -- is
the one change that would remove it while looking like a feature. A gate test asserts
this module does not grow one.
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
    BARS_DEFAULT_RANGE,
    RANGES,
    SCOPE_UNAVAILABLE_KINDS,
    AccountOut,
    BarsOut,
    HoldingOut,
    PnlOut,
    PortfolioOut,
    TxnListOut,
    get_accounts,
    get_bars,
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

    Every money field is a string, and anything that could not be computed is null and
    never zero. `total_value` is null unless *every* position was priced.

    `account` is validated as `>= 1` and is otherwise not checked for existence: an id
    belonging to nobody selects no transactions, and an empty portfolio is the truthful
    answer. An id belonging to another user is filtered by `user_id` in the same
    statement and cannot leak a holding.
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

    Carries no figures, deliberately: a switcher that waited for pricing would be
    unusable in exactly the states somebody reaches for it -- a feed down, or a 422 over
    the unfoldable transaction they are trying to locate. `data_quality` has no meaning
    here either, since an account either exists or does not.
    """
    async with get_pool().connection() as conn:
        return await get_accounts(conn, user_id=DEMO_USER)


@router.get(
    "/accounts/all",
    summary="Every account, closed ones included, and what a form may enter",
)
async def all_accounts() -> AccountsOut:
    """The account panel's read: every account, closed ones included.

    `GET /v1/accounts` answers **which scopes may I look at** and filters closed accounts
    out. This answers **which accounts do I have** and must not, because a panel that
    could not show a closed one would leave a mistaken closure with no way back.

    A second endpoint rather than a boolean parameter, since the two answers are not
    interchangeable and a flag makes handing the wrong one to a scope switcher the
    shorter thing to write. The shapes differ too: this one carries `kinds` and
    `currencies`, the vocabularies a form draws its controls from, which the switcher has
    no use for. They travel on the wire because a hard-coded list in a component goes
    stale the day the closed set moves, invisibly.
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

    **An unavailable range is a 200, not a 4xx.** `1H` is a legitimate thing to ask for
    and the answer is that this deployment cannot compute it yet, so `available: false`
    plus a reason lets the control that was pressed report why. A 400 would make a client
    guess whether it had sent a bad request or met a limitation. An unknown range name
    answers the same way, with a message naming the ranges that do exist.

    A day inside the window that could not be stated produces **no point** and is counted
    in `withheld_days`, with the symbols responsible in `incomplete`. Plotting the rest
    would draw a line that dips wherever a history begins, which reads as a loss.

    The window ends at the last settled session rather than at now, because every point
    is a close and today's live price is a different kind of figure.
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
    """Everything the ledger and the feed know about one instrument's position.

    **An unknown symbol is a 200 with a token, not a 404.** A caller has to tell *never
    existed* from *not held in this account*, and a 404 carrying that distinction only in
    `detail` would put a client on backend prose. The token is a member of
    `SCOPE_UNAVAILABLE_KINDS`, the same two `GET /v1/pnl?symbol=` answers with, because
    "no such instrument" is one fact however many endpoints are asked it.

    `weight` and `cost_share` are shares of portfolio-wide denominators, so this row is
    picked out of the same valuation `/v1/positions` serves rather than computed alone --
    otherwise both would read as 100% here and as their true fraction there.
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

    **This endpoint cannot 422, and that is a requirement rather than an omission.** It
    folds nothing and prices nothing, so the read that displays the cause of a fold
    failure does not share a failure mode with the reads that report the symptom.

    Every row is returned, including a `fee` -- the one kind with no folding rule -- and
    any reversing row. Hiding them would turn a loud "there is no rule for this" into a
    silently shorter history.

    `fold_effect` is a closed token from `domain/ledger.FOLD_EFFECTS` and
    `stops_the_fold` is derived from it there. Two fields rather than a boolean, because
    two independent things stop the fold: a kind with no rule, and a reversing row whose
    kind has one that must not be applied. A reader sent to check the transaction kind
    for the second cause would find nothing wrong with it.

    There is no `as_of` and no paging. The ledger is small by construction, and a `limit`
    would be the first thing to make a reader wonder whether the history they are reading
    is complete -- which is the question this page exists to answer.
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

    **Every amount is a string, and so is every id.** A `Decimal`-annotated field would
    accept a JSON float and convert it, which is a float that touched money on its way
    in, silently and on a path no gate watches. The pattern bounds length as well as
    shape, so a thousand-digit body is refused before any parsing.

    **`quantity` is unsigned and there is no field for the sign.** The negation is
    `domain/ledger.signed_quantity`'s. A signed quantity on the wire is a client that can
    disagree with the ledger's convention, and the disagreement would pass every CHECK: a
    `buy` of -5 is refused, but a `sell` of -5 submitted as a `buy` is not.

    `extra="forbid"`, because a body is a contract between a deployed frontend and a
    deployed API, and a silently ignored field is a transaction somebody believes they
    entered.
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
    """Append one transaction to the ledger.

    **Ten outcomes, and every refusal is a 200 with a token.** Eight of them are
    refusals a person has to tell apart: a split with no ratio and a buy with no price
    are different mistakes wanting different sentences, and a branch answered with
    `problem+json` would be absent from this schema and arrive at a client as `unknown`.

    **Malformed shape is still a 422**, and the split is deliberate: "3.7.2 is not a
    number" is a broken client, and "a split needs a ratio" is a rule about ledgers.

    No `user_id`, ever. No delete and no correction either: `txn` is append-only, so a
    correction is a row of its own with its own route, `POST /v1/txn/reverse`. It is not
    a mode of this one, because none of its fields are a caller's to supply.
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

    **Every other field is derived, and that is the security property.** A correction's
    kind, quantity, price, fee and ratio come from `domain/ledger.mirror_of` applied to
    the row being corrected. Accepting one on the body would let a caller claim to undo a
    purchase of ten shares while writing a row that undoes one -- accepted by every
    CHECK and invisible in every figure, because pair removal never reads either row's
    arithmetic. A field the server can derive is a field a client can contradict.

    `txn_id` is digits in a string, like every id on this API: an id is opaque rather
    than arithmetic. `extra="forbid"`, so a body carrying `quantity` is a 422 rather than
    a silently ignored claim, with an adversarial test for it.
    """

    model_config = ConfigDict(extra="forbid")

    txn_id: str = Field(
        pattern=_ID, description="The row to correct, by id from GET /v1/txn."
    )
    note: str | None = Field(default=None, max_length=500)


@router.post("/txn/reverse", summary="Append the row that corrects another one")
async def reverse_txn(body: ReverseBody) -> TxnWriteOut:
    """Append the row that corrects another one.

    Seven outcomes, all of them a 200 with a token, and a **different closed set** from
    `POST /v1/txn`'s ten -- `services/ledger.REVERSE_OUTCOMES`. Two members overlap and
    the rest do not: refusing the kind somebody chose in a form and refusing the kind of
    a row already in the ledger are two sentences.

    `TxnWriteOut` is shared deliberately, because "what happened, and the id if a row was
    written" is the same question. `txn_id` carries the **new** row -- the correction --
    rather than the one it corrects, which the caller already had.
    """
    async with get_pool().connection() as conn:
        return await reverse_transaction(
            conn, user_id=DEMO_USER, txn_id=int(body.txn_id), note=body.note
        )


class AccountBody(BaseModel):
    """One hand-created account.

    Three fields and no `is_active`: a create that could arrive already closed is a state
    with no reader, and closing is its own route because it is its own decision.
    `extra="forbid"`, so a body carrying it is a 422.

    **No idempotency key, and the asymmetry with `TxnBody` is the point.** Two identical
    trades are two legitimate rows, so only a key tells a repeated submission from a
    second purchase; an account's identity **is** `(user_id, name)`, so the table is the
    deduplication and a second press answers `already_exists`.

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
    """Create one account.

    Five outcomes, all of them a 200 with a token, because a name that is too long and a
    name already taken are different mistakes wanting different sentences.

    Malformed shape is still a 422, the same split `POST /v1/txn` draws: "name is 40
    kilobytes" is a broken client, and "that name is taken" is a rule about accounts.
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
    """Close one account. Not deleting it, and not renaming it.

    The row keeps its id and every `txn` still points at it, so a closed account keeps
    its history in every figure. What changes is that the scope switcher stops offering
    it and the entry form stops accepting it.

    `account` is not on ARCHITECTURE section 6's append-only list, which is what makes an
    `UPDATE` legitimate here while the `txn` table next door forbids one.

    The id is in the path and the scoping is not: `store/ledger.account_by_id` carries
    the user in its `WHERE`, so a caller trying somebody else's id gets `unknown_account`
    rather than a 404 that would confirm the row exists.
    """
    async with get_pool().connection() as conn:
        return await deactivate(conn, user_id=DEMO_USER, account_id=account_id)


# Re-exported for the same reason `KNOWN_RANGES` is: a test asserts the endpoints refuse
# with exactly the tokens the frontend has copy for, and two lists would drift silently --
# a kind with no message renders as a sentence nobody wrote.
KNOWN_SCOPE_REFUSALS = SCOPE_UNAVAILABLE_KINDS


@router.get(
    "/bars/{symbol}",
    summary="One instrument's daily closes over a window",
)
async def bars(
    symbol: _SYMBOL,
    range_name: Annotated[
        str,
        Query(
            alias="range",
            max_length=16,
            description=(
                "Reuses `/v1/pnl`'s vocabulary. `1W`, `1M`, `1Y` and `since` have points; "
                "`1D` and `1H` are shorter than this series' resolution and fall back to "
                "the default, the same tolerance an unknown range gets."
            ),
        ),
    ] = BARS_DEFAULT_RANGE,
) -> BarsOut:
    """What this instrument traded at, day by day.

    **An unknown symbol is a 200 with a token**, as `GET /v1/holdings/{symbol}` answers and
    for its reason: a caller has to tell "never existed" from the other refusals, and a 404
    carrying that only in `detail` puts a client on backend prose.

    **No `account` parameter, and its absence is the design.** A price is a fact about the
    instrument; scoping it would imply the series differs by account, and
    `not_held_in_scope` -- which every other symbol endpoint here can answer -- is not
    something that can be true of a price. The page passes its scope to the *holding* read
    beside this one, where it belongs.

    The series is `raw` and says so on the wire. See `services/portfolio.get_bars`: a price
    chart shows what traded, and what that costs across a split is a question about the
    baseline drawn over it rather than about the prices.
    """
    async with get_pool().connection() as conn:
        result = await get_bars(conn, user_id=DEMO_USER, symbol=symbol, range_name=range_name)
    return result.as_json()
