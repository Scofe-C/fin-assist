"""The ledger's write path, and the catalogue a form has to render before it.

`txn` has had one writer since migration 002 -- `scripts/seed_demo_portfolio.py`,
reading a JSONL fixture -- so "change what I hold" had no answer anywhere in the
product. In an append-only model the answer is not an edit: **changing a holding is
writing another transaction**, and this module is the first place that can happen at
a person's request.

## Where each rule lives, and why none of them lives here

Three layers answer three different questions and this module composes them; it
decides nothing on its own, which is the property that keeps the form and the
database from disagreeing.

- `domain/ledger.check_entry` owns the per-kind field rules. They are the four CHECKs
  in 002_ledger.py read as questions about a form, and mirroring them is the same
  discipline `types.TXN_KINDS` follows. A second scheme invented in a route is a
  scheme that drifts from the one that really rejects a write.
- `domain/ledger.signed_quantity` owns the sign. The form submits an unsigned
  magnitude, because negating a decimal string is arithmetic and the frontend confines
  arithmetic to `lib/money.ts`.
- This module owns only what needs I/O to answer: does that instrument exist, is that
  account this user's, and is that date in the future.

## The currency is not a field

`txn.currency` has no CHECK tying it to `instrument.currency`, and `domain/valuation`
assumes in as many words that "every input's currency is the instrument's, so there is
nothing to convert". A form field able to contradict the assumption the fold runs under
is a defect waiting for its first multi-currency portfolio, so the currency is read off
the instrument and never submitted.

## "Today" is the user's today, and only an *entry* asks

A future `trade_date` is refused, and whose calendar decides is a real choice. A
**correction** does not ask at all: it takes the date of the row it corrects, so that the
pair travels as a unit through every windowed read. `reverse_transaction` says why at
length, and the short version is that `trade_date` is not only a label -- it is what every
`as_of` filter in the system tests. It is not
`settled_utc_day()`, which is yesterday and would refuse a trade somebody made this
morning. It is not UTC, which refuses a trade made this evening in Shanghai. It is today
in `app_user.timezone` -- the column has existed since 002 and this is a hand-typed date,
so the person's own calendar is the one that was in front of them.

Note this is deliberately **not** a market-calendar question. `market_clock` can say
whether XNAS was open on a date, and refusing a trade on a closed day would be refusing a
correction somebody is entitled to make; the only thing knowable enough to refuse is a
date that has not happened.

## Correcting one, and why it is a second function rather than a mode

`reverse_transaction` writes the other half of the append-only story. It takes an **id**
and nothing else that matters: every field of the row it writes is derived by
`domain/ledger.mirror_of` from the row being corrected, so a caller cannot submit a
correction that disagrees with what it claims to correct. That is the same reasoning the
currency follows above -- a field able to contradict the assumption the fold runs under is
a defect waiting for its first user -- applied to five fields instead of one.

Its refusals are a **separate closed set** from `WRITE_OUTCOMES`. Three of them come from
`domain/ledger.REVERSAL_REFUSALS` and three need a database. Merging the two sets would
let the entry form render a sentence that only a correction can produce, which is the
shape the preferences work already split three ways.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import TypedDict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from psycopg import AsyncConnection

from app.domain import ledger as ledger_domain
from app.store import instruments as instrument_store
from app.store import ledger as ledger_store
from app.store import users as user_store

# Every way this write can end, as a closed set.
#
# `written` and `already_written` are two answers and not one, for the reason
# `insert_txn` returns an id rather than a bool: at-least-once delivery plus an
# append-only table means a replay is a thing that happened, and there is no correcting
# record for an audit table that claimed two entries where somebody typed one.
#
# The five refusals from `domain/ledger.ENTRY_REFUSALS` are spliced in rather than
# restated, so a rule added there cannot arrive here as an outcome nothing has a
# sentence for. The three added below are the ones that need a database to answer.
WRITTEN = "written"
ALREADY_WRITTEN = "already_written"
UNKNOWN_INSTRUMENT = "unknown_instrument"
UNKNOWN_ACCOUNT = "unknown_account"
FUTURE_TRADE_DATE = "future_trade_date"

WRITE_OUTCOMES = (
    WRITTEN,
    ALREADY_WRITTEN,
    *ledger_domain.ENTRY_REFUSALS,
    UNKNOWN_INSTRUMENT,
    UNKNOWN_ACCOUNT,
    FUTURE_TRADE_DATE,
)

# Every way a correction can end, as its own closed set.
#
# **Not an extension of `WRITE_OUTCOMES`.** They share two members and nothing else:
# `unsupported_kind` refuses a kind somebody chose in a form, `unsupported_target_kind`
# refuses the kind of a row that is already in the ledger, and one sentence cannot say
# both. `future_trade_date` cannot occur here at all -- the date is not submitted.
#
# `UNKNOWN_TXN` is deliberately one answer to two situations, and `txn_for_reversal` says
# why: a scoped read cannot tell "no such row" from "not yours" without confirming the
# existence of a row the caller may not see.
UNKNOWN_TXN = "unknown_txn"
ALREADY_REVERSED = "already_reversed"

REVERSE_OUTCOMES = (
    WRITTEN,
    ALREADY_WRITTEN,
    UNKNOWN_TXN,
    ALREADY_REVERSED,
    *ledger_domain.REVERSAL_REFUSALS,
)


class InstrumentOut(TypedDict):
    """One row of the selector, and the currency the form must not ask for."""

    id: int
    display_symbol: str
    exchange: str
    currency: str
    asset_class: str
    name: str | None


class InstrumentsOut(TypedDict):
    """The catalogue, plus the vocabularies a form has to render controls for.

    `kinds` travels on the wire rather than being a literal in the component, which is
    the `choices` precedent from the preferences work: a hard-coded list in JSX is a list
    that goes stale the day `FOLDABLE_KINDS` moves, and the staleness is invisible --
    the form keeps rendering and simply offers the wrong set.

    `today` is here for the same reason. The form needs a `max` on its date input and
    the answer is the user's today, which the browser cannot compute: it knows the
    reader's device timezone, and `app_user.timezone` is a stored setting that may
    differ. A client-computed bound would disagree with the server's refusal.
    """

    instruments: list[InstrumentOut]
    kinds: list[str]
    today: str


class TxnWriteOut(TypedDict):
    """A 200 with a token, the shape `AckOut` and `PreferenceWriteOut` already use.

    `txn_id` is the new row on the one branch that made one, and `None` everywhere else
    -- including on `already_written`, where a row exists and this call did not create
    it. Returning the pre-existing id would make the two branches indistinguishable to
    anything that only looked at this field, which is the distinction the whole outcome
    set is here to keep.
    """

    outcome: str
    txn_id: int | None


def _out(instrument: instrument_store.Instrument) -> InstrumentOut:
    return {
        "id": instrument.id,
        "display_symbol": instrument.display_symbol,
        "exchange": instrument.exchange,
        "currency": instrument.currency,
        "asset_class": instrument.asset_class,
        "name": instrument.name,
    }


def today_for(timezone: str) -> date:
    """Today in the user's own timezone, falling back to UTC on an unknown zone.

    The fallback is deliberate and it is the lenient direction: an unrecognised
    timezone string is a data problem in our own table, and the wrong answer to make
    is refusing somebody's trade over it. UTC's today is never more than a day from any
    real one, and the refusal it produces is at worst "not yet" rather than "never".
    """
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = UTC
    return datetime.now(tz=zone).date()


async def list_instruments(conn: AsyncConnection, *, user_id: int) -> InstrumentsOut:
    """Everything the transaction form needs before anything has been typed.

    One call rather than three, because a form cannot be drawn from two of them: a
    selector with no kinds is a control that cannot be submitted, and a date input with
    no bound is one that accepts a trade next March.

    `user_id` is taken for `today` alone, which is the only per-user thing here. The
    catalogue itself is not scoped -- an instrument is not owned by anybody, and the
    accounts a transaction can land in come from `/v1/accounts`, which already exists.
    """
    rows = await instrument_store.active_instruments(conn)
    user = await user_store.fetch(conn, user_id=user_id)
    timezone = "UTC" if user is None else user["timezone"]
    return {
        "instruments": [_out(row) for row in rows],
        # Sorted, so the wire bytes do not depend on set iteration order.
        "kinds": sorted(ledger_domain.ENTERABLE_KINDS),
        "today": today_for(timezone).isoformat(),
    }


async def add_transaction(
    conn: AsyncConnection,
    *,
    user_id: int,
    account_id: int,
    instrument_id: int,
    kind: str,
    trade_date: date,
    magnitude: Decimal,
    price: Decimal | None,
    fee: Decimal,
    split_ratio: Decimal | None,
    external_id: str,
    note: str | None = None,
) -> TxnWriteOut:
    """Write one transaction, or say why not.

    Every refusal is a returned token rather than a raise, for the two reasons
    `alerts.py` gives at length: the page has to tell them apart, and
    `check_openapi_drift` guards what a handler *declares*, so a branch living in a
    `problem+json` body is absent from `openapi.json` and reaches the frontend as
    `unknown`.

    ## The order of the checks is not arbitrary

    The pure ones run first. `check_entry` needs no database, so a form submitted with a
    kind nothing folds is refused before any lookup -- which keeps the cheapest refusal
    the fastest and, more usefully, keeps the refusal independent of whether the
    instrument happened to exist.

    ## A split writes one row, for one account

    `fold_positions` runs per account, so a split is one row per account holding the
    instrument -- the demo fixture records this under `a_split_needs_a_row_per_account`,
    after one row folded 396 shares into 1584. This function writes exactly the row it
    was asked for, in the account it was given. Fanning a split out over every account
    holding the instrument would be this code deciding on somebody's behalf which of
    their accounts a corporate action touched, and the copy on the form says so instead.
    """
    refusal = ledger_domain.check_entry(
        kind=kind, magnitude=magnitude, price=price, split_ratio=split_ratio
    )
    if refusal is not None:
        return {"outcome": refusal, "txn_id": None}

    user = await user_store.fetch(conn, user_id=user_id)
    timezone = "UTC" if user is None else user["timezone"]
    if trade_date > today_for(timezone):
        return {"outcome": FUTURE_TRADE_DATE, "txn_id": None}

    instruments = await instrument_store.by_ids(conn, [instrument_id])
    instrument = instruments.get(instrument_id)
    if instrument is None:
        return {"outcome": UNKNOWN_INSTRUMENT, "txn_id": None}

    accounts = await ledger_store.accounts_for(conn, user_id=user_id)
    if all(account.account_id != account_id for account in accounts):
        # Scoped by the user's own account list rather than by a `WHERE user_id`
        # on the insert. The foreign key only says the account exists; it says
        # nothing about whose it is, and an unscoped write is the failure mode
        # `alerts.py` describes for a surrogate-id route.
        return {"outcome": UNKNOWN_ACCOUNT, "txn_id": None}

    txn_id = await ledger_store.insert_txn(
        conn,
        user_id=user_id,
        account_id=account_id,
        instrument_id=instrument_id,
        kind=kind,
        trade_date=trade_date,
        quantity=ledger_domain.signed_quantity(kind, magnitude),
        price=price,
        fee=fee,
        # Off the instrument, never off the form. See the module docstring.
        currency=instrument.currency,
        split_ratio=split_ratio,
        external_id=external_id,
        note=note,
    )
    if txn_id is None:
        return {"outcome": ALREADY_WRITTEN, "txn_id": None}
    return {"outcome": WRITTEN, "txn_id": txn_id}
async def reverse_transaction(
    conn: AsyncConnection,
    *,
    user_id: int,
    txn_id: int,
    note: str | None = None,
) -> TxnWriteOut:
    """Undo one transaction by appending the row that cancels it, or say why not.

    The product's first correction. `txn` is append-only, so this writes rather than
    edits, and `domain/ledger.reversal_pairs` is what makes the pair disappear from every
    figure while both rows stay in the table for somebody to read.

    ## The order of the checks, and why the cheapest is not first here

    `add_transaction` runs its pure checks first because they need no database. This
    function has nothing pure to run until it knows what it is correcting -- every rule
    below is about the *target*. So the read comes first, and then the three questions the
    schema does not answer, in the order a reader would ask them.

    `reverses_a_reversal` is refused rather than resolved. Chains would turn pair removal
    from one scan into a graph walk over a self-referencing FK with no cycle guard, and
    order-independence is the whole benefit that removal bought. Re-instating a row
    corrected by mistake is already expressible: enter the original again.

    ## The dry run is the only check that needs the rest of the ledger

    Removing a purchase whose shares a later sale consumed leaves that sale folding
    against an average cost of zero, which reports the whole proceeds as profit. So the
    fold is simulated before the write, over the target's **own account** -- the fold runs
    per account, so no other account can change the answer -- and `oversold_after_removal`
    is asked. Its result is filtered to the target's instrument: an unrelated short
    elsewhere in the same account is not this correction's fault and must not veto it.

    `date.max` rather than today, because solvency is a question about the whole ledger
    and not about a window. A future-dated row cannot be entered through this API, but the
    seed can write one and a windowed read would silently exclude it.

    ## Two things that are derived, and one that is not stored

    `external_id` is **deterministic**: `reverse:{txn_id}`. A correction's identity *is*
    the row it corrects, which is the same argument the report mail's dedup key makes for
    using the period's natural identity rather than a surrogate. The consequence is worth
    having: re-rendering the page and pressing again cannot write a second row, so the
    idempotency does not depend on a token surviving a redirect.

    `trade_date` is the **target's own date**, and it very nearly was not.

    The argument for today's date was that removal is retroactive, so the date changes no
    figure -- which would leave it free to record when the fix was made. That argument is
    wrong, and a live check is what showed it: `trade_date` also decides **visibility**.
    Every windowed read filters on it in SQL, and `services/portfolio`'s series reads end
    at `settled_utc_day()`, which is yesterday. A correction dated today was therefore
    absent from the rows the series folded, the pair never formed, and the mistaken
    holding stood on every intermediate day of a chart whose endpoints were both correct.

    So the pair carries one date and travels as a unit through every filter, SQL or pure.
    Nothing is lost by it: `txn.created_at` defaults to `now()` and is the honest record
    of when the correction was typed. And the ledger reads better for it -- the display
    sort is `(trade_date DESC, id DESC)`, so a correction sits immediately above the row
    it corrects instead of at the top of the table away from it.

    A consequence worth naming: `future_trade_date` cannot occur on this path. The date
    is not submitted, and a stored row's date has already been through that check.
    """
    target = await ledger_store.txn_for_reversal(conn, user_id=user_id, txn_id=txn_id)
    if target is None:
        return {"outcome": UNKNOWN_TXN, "txn_id": None}
    if target.txn.reverses_txn_id is not None:
        return {"outcome": ledger_domain.REVERSES_A_REVERSAL, "txn_id": None}
    if target.already_reversed:
        return {"outcome": ALREADY_REVERSED, "txn_id": None}
    if target.txn.kind not in ledger_domain.REVERSIBLE_KINDS:
        return {"outcome": ledger_domain.UNSUPPORTED_TARGET_KIND, "txn_id": None}

    by_account = await ledger_store.txns_by_account(
        conn, user_id=user_id, as_of=date.max, account_id=target.account_id
    )
    oversold = ledger_domain.oversold_after_removal(
        by_account.get(target.account_id, []), frozenset({txn_id})
    )
    if target.txn.instrument_id in oversold:
        return {"outcome": ledger_domain.OVERSELLS_POSITION, "txn_id": None}

    mirror = ledger_domain.mirror_of(target.txn)
    new_id = await ledger_store.insert_txn(
        conn,
        user_id=user_id,
        account_id=target.account_id,
        instrument_id=target.txn.instrument_id,
        kind=mirror.kind,
        # The target's own date, so the pair survives every windowed read as a unit. See
        # the docstring: this was today's date until a live series check found the phantom
        # holding it left on the days between.
        trade_date=target.txn.trade_date,
        quantity=mirror.quantity,
        price=mirror.price,
        fee=mirror.fee,
        currency=target.txn.currency,
        split_ratio=mirror.split_ratio,
        external_id=f"reverse:{txn_id}",
        reverses_txn_id=txn_id,
        note=note,
    )
    if new_id is None:
        return {"outcome": ALREADY_WRITTEN, "txn_id": None}
    return {"outcome": WRITTEN, "txn_id": new_id}
