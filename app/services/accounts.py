"""Creating and closing an account. The `txn` ledger's other dimension.

`account` has had one writer since migration 020: that migration, which seeds three
names -- Main brokerage, Retirement, Crypto exchange. They are demo data, they are wrong
for a real person, and until this module the only way to be rid of them was to write
another migration. So the scope switcher spoke somebody else's vocabulary permanently.

Its own module rather than more of `services/ledger.py`, following
`services/instruments.py`: one resource, one module. What `services/ledger` owns is the
ledger's *write path*; an account is the thing a ledger row is filed under, and the two
have no shared decision beyond `accounts_for`, which both read.

## Two closed sets, and they are not one

`CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES` share `unknown_account` with nothing and
each other with nothing. Merging them would let the create form render a sentence only a
closure can produce, which is the three-way split the preference work landed on --
`WRITE_OUTCOMES`, `PROPOSAL_OUTCOMES`, `DECISION_OUTCOMES`, three sets over one
`outcome` string with three owners.

## Where each rule lives

- `domain/accounts.check_account` owns the per-field rules and `normalise_name` owns the
  trim, for the reason `domain/ledger.check_entry` owns the ledger's: a second scheme
  invented in a route is a scheme that drifts from the one that really rejects a write.
- `domain/venues.admissible_currencies()` owns which currencies exist at all.
- This module owns only what needs the table to answer: is that name already taken --
  including in a different case -- is that account this user's, and would closing it
  leave nothing to file a transaction under.
"""

from __future__ import annotations

from typing import TypedDict

from psycopg import AsyncConnection

from app.domain import accounts as accounts_domain
from app.domain.venues import admissible_currencies
from app.store import ledger as ledger_store
from app.store import users as user_store

# Every way a create can end, as a closed set. The three refusals from
# `domain/accounts.ACCOUNT_REFUSALS` are spliced in rather than restated, so a rule added
# there cannot arrive here as an outcome nothing has a sentence for -- the arrangement
# `services/ledger.WRITE_OUTCOMES` has with `ENTRY_REFUSALS`.
#
# `already_exists` and not `already_written`: nothing was written and the row that
# blocked it is not one this call made, which is the same answer `create_instrument`
# gives and for the same reason -- the identity is the natural key, so a second press is
# a collision rather than a replay.
CREATED = "created"
ALREADY_EXISTS = "already_exists"

CREATE_OUTCOMES = (CREATED, ALREADY_EXISTS, *accounts_domain.ACCOUNT_REFUSALS)

# Every way a closure can end. Four, and the last one is a decision rather than a
# constraint the database carries.
DEACTIVATED = "deactivated"
ALREADY_INACTIVE = "already_inactive"
UNKNOWN_ACCOUNT = "unknown_account"
LAST_ACTIVE_ACCOUNT = "last_active_account"

DEACTIVATE_OUTCOMES = (DEACTIVATED, ALREADY_INACTIVE, UNKNOWN_ACCOUNT, LAST_ACTIVE_ACCOUNT)


class AccountRowOut(TypedDict):
    """One account on the wire, for the panel that manages them.

    `is_active` travels, which is the whole difference from what `GET /v1/accounts`
    already returns: that read answers "which scopes may I look at" and filters closed
    ones out, and this one answers "which accounts do I have" and must not. A panel that
    could not show a closed account would leave a mistaken closure with no way back.
    """

    account_id: int
    name: str
    kind: str
    base_currency: str
    is_active: bool


class AccountsOut(TypedDict):
    """Every account, plus the vocabularies a form has to render controls for.

    `kinds` and `currencies` travel on the wire rather than being literals in the
    component, which is the `choices` precedent from the preferences work and the same
    argument `InstrumentsOut` makes for `kinds`: a hard-coded list in JSX is a list that
    goes stale the day the closed set moves, and the staleness is invisible -- the form
    keeps rendering and simply offers the wrong set.

    `default_currency` is the user's own reporting currency, and it is here because the
    form has to preselect something. `account.base_currency` is NOT NULL with no default
    and **nothing reads it yet**, so making somebody choose it from scratch would be
    asking a question this build cannot act on; preselecting the currency they already
    report in is the answer that is right whenever there is only one.
    """

    accounts: list[AccountRowOut]
    kinds: list[str]
    currencies: list[str]
    default_currency: str


class AccountWriteOut(TypedDict):
    """A 200 with a token, the shape `TxnWriteOut` and `PreferenceWriteOut` already use.

    `account_id` is the new row on the one branch that made one, and `None` everywhere
    else -- including on `already_exists`, where a row with that name exists and this
    call did not create it. `create_instrument` returns the colliding id there, and this
    deliberately does not: an instrument's id is what a caller needs next in order to
    trade it, while a colliding account name is a thing to rename rather than to use.
    """

    outcome: str
    account_id: int | None


def _out(row: ledger_store.AccountRow) -> AccountRowOut:
    return {
        "account_id": row.account_id,
        "name": row.name,
        "kind": row.kind,
        "base_currency": row.base_currency,
        "is_active": row.is_active,
    }


async def list_accounts(conn: AsyncConnection, *, user_id: int) -> AccountsOut:
    """Everything the account panel needs before anything has been typed.

    One call rather than three, for the reason `list_instruments` gives: a form cannot be
    drawn from two of them, and a `kind` control with no vocabulary is a control that
    cannot be submitted.

    Reads `all_accounts` and not `accounts_for`, which is the whole reason this endpoint
    is not the existing `GET /v1/accounts`. That one answers "which scopes may I look
    at"; this one answers "which accounts do I have", and a closed account belongs in
    exactly one of those two answers.
    """
    rows = await ledger_store.all_accounts(conn, user_id=user_id)
    user = await user_store.fetch(conn, user_id=user_id)
    return {
        "accounts": [_out(row) for row in rows],
        # Sorted, so the wire bytes do not depend on set iteration order.
        "kinds": sorted(accounts_domain.ACCOUNT_KINDS),
        "currencies": list(admissible_currencies()),
        "default_currency": "USD" if user is None else user["base_currency"],
    }


async def create_account(
    conn: AsyncConnection,
    *,
    user_id: int,
    name: str,
    kind: str,
    base_currency: str,
) -> AccountWriteOut:
    """Create one account, or say why not.

    Every refusal is a returned token rather than a raise, for the two reasons
    `add_transaction` gives: the page has to tell them apart, and `check_openapi_drift`
    guards what a handler *declares*, so a branch living in a `problem+json` body is
    absent from `openapi.json` and reaches the frontend as `unknown`.

    ## Case-insensitive collision is checked here, and it is deliberately not a migration

    `UNIQUE (user_id, name)` is **case-sensitive**, so `main brokerage` and
    `Main brokerage` both fit -- while migration 020's own DDL comment says "Two accounts
    with one name is a scope switcher a person cannot use". The constraint does not
    deliver the comment.

    Unit 42 met the same shape and took the other road: a pre-check *plus* a partial
    unique index, because the index could be added without deciding anything else. Here
    it cannot. A `UNIQUE (user_id, lower(name))` has to answer whether a **closed**
    account's name may be reused, and the existing constraint already answers no --
    changing that means replacing a shipped constraint rather than adding one, which is a
    decision about account lifecycle and not about this form. So the case-insensitive
    half is a pre-check, the exact-match half stays structural, and the difference from
    Unit 42 is stated here rather than left to read as inconsistency.

    The comparison uses `casefold()` and not `lower()`: it is the one of the two that is
    right for text outside ASCII, and account names are typed by a person.

    ## The order of the checks

    Pure first, as `add_transaction` does: `check_account` needs no database, so a name
    that is too long is refused before any lookup, which keeps the cheapest refusal the
    fastest and keeps it independent of what the table happens to hold.
    """
    normalised = accounts_domain.normalise_name(name)
    refusal = accounts_domain.check_account(
        name=normalised, kind=kind, base_currency=base_currency
    )
    if refusal is not None:
        return {"outcome": refusal, "account_id": None}

    existing = await ledger_store.all_accounts(conn, user_id=user_id)
    wanted = normalised.casefold()
    if any(row.name.casefold() == wanted for row in existing):
        # Closed accounts count. `UNIQUE (user_id, name)` would refuse the exact match
        # anyway, and answering `already_exists` for a name a reader cannot see in the
        # panel would be baffling -- which is why `all_accounts` shows the closed ones.
        return {"outcome": ALREADY_EXISTS, "account_id": None}

    account_id = await ledger_store.insert_account(
        conn, user_id=user_id, name=normalised, kind=kind, base_currency=base_currency
    )
    if account_id is None:
        # The constraint won a race the pre-check could not: two requests reading the
        # table at the same instant both find the name free. Same shape as
        # `reverse_transaction`'s `already_written`, and the reason the pre-check is not
        # made redundant by the constraint -- this function answers with a token, and a
        # `UniqueViolation` raised here would poison the transaction instead.
        return {"outcome": ALREADY_EXISTS, "account_id": None}
    return {"outcome": CREATED, "account_id": account_id}


async def deactivate(
    conn: AsyncConnection, *, user_id: int, account_id: int
) -> AccountWriteOut:
    """Close one account, or say why not.

    ## A read then a write, because one statement cannot say three things

    A conditional `UPDATE ... WHERE id AND user_id AND is_active` returns zero rows for
    three situations -- no such id, not this user's, already closed -- and the first two
    are one answer while the third is a different one. `account_by_id` separates them.
    Both statements run in the caller's transaction, so the intermediate state is not
    observable.

    ## The last active account is refused, and that is this unit's one real decision

    `add_transaction` validates against `accounts_for`, which filters `is_active`. So
    closing the last open account makes **every** subsequent entry answer
    `unknown_account`: a successful action that permanently breaks a different feature,
    which is the shape `POST /v1/txn`'s docstring refused when it declined to offer a
    correction whose successful use blanked the portfolio.

    The count is of *active* accounts and is taken from the same read, so it cannot
    disagree with what the panel is showing.

    ## What closing does not do

    It does not touch a single `txn`. `txns_by_account` has never filtered `is_active`
    and must not start: a closed account still owns its history, every figure that
    included it still includes it, and the combined view is unchanged. What changes is
    that the switcher stops offering it and the entry form stops accepting it -- intent,
    not fact, which is the same distinction Block 02 draws between a watchlist tier and a
    holding.
    """
    rows = await ledger_store.all_accounts(conn, user_id=user_id)
    target = next((row for row in rows if row.account_id == account_id), None)
    if target is None:
        return {"outcome": UNKNOWN_ACCOUNT, "account_id": None}
    if not target.is_active:
        return {"outcome": ALREADY_INACTIVE, "account_id": None}
    if sum(1 for row in rows if row.is_active) <= 1:
        return {"outcome": LAST_ACTIVE_ACCOUNT, "account_id": None}

    closed = await ledger_store.deactivate_account(
        conn, user_id=user_id, account_id=account_id
    )
    if not closed:
        # Another request closed it between the read and the write. `already_inactive` is
        # the true answer to what this call did, and it is the same sentence the
        # pre-check would have produced -- so the race is invisible to a reader, which is
        # the point of answering it rather than raising.
        return {"outcome": ALREADY_INACTIVE, "account_id": None}
    return {"outcome": DEACTIVATED, "account_id": account_id}
