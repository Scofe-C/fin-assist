"""Creating an instrument the seed never had, and the three gates that has to pass.

Every `instrument` row in this build arrived through a migration -- 013, 019 and 025 --
so adding a symbol meant editing code, running Alembic, and remembering four things a
migration comment happened to record. This is that, at runtime, with the four things
enforced instead of remembered.

The write itself is one INSERT. What makes it a unit is that three separate things break
**later and elsewhere** if it is done unguarded, and none of them is caught by anything
running at write time:

1. **The venue.** `domain/venues` owns it. What looked like one closed set of exchanges
   is two that disagree, and neither is the right question -- see that module.
2. **The Finnhub quota.** The free tier caps a websocket connection at
   `providers/finnhub.MAX_SYMBOLS` and the existing check fires at **subscribe** time,
   which is the next reconnect, where it takes the other fifty symbols down with it.
   Counted here, before the row exists.
3. **One tick feed per instrument.** `bars.upsert_minute_bars` is a column-wise merge, so
   two feeds reporting the same trades have their `volume` and `tick_count` **added**
   under whichever `src` wrote last. The row then describes neither feed and nothing goes
   red. `tests/contract/test_instrument_aliases.py` reads the seed migrations and must
   keep doing so -- hand-inserting an overlapping row is the documented way to exercise
   Finnhub out of hours -- so `store.stream_srcs_for` is a **second** check at a second
   door rather than a relocation of that one.

## And two things this write must not do

**No `watchlist` row.** `alert_rule` has no `instrument_id`; a rule fans out over every
T1 instrument the user has. Migration 025 records that 019 did exactly this once, put the
seeded drawdown rule onto an instrument with no reference price, and turned five alert
contract tests red. Block 02 also separates subscription *intent* from the *fact* of
holding, and adding an instrument is neither.

**No claim that the feed is live.** The streamer reads `aliases_for` when it subscribes,
so a new alias does nothing until that process reconnects. That is a state, and a state
gets a sentence rather than silence -- it travels on the response and the page renders it.

## The history is a job, and the enqueue is in this transaction

A three-year fetch is tens of seconds across two providers and must not share a fate with
the request. `backfill_instrument` is enqueued inside the create's own transaction, which
is the property that matters: an instrument that exists and a backfill that will run
commit together or not at all -- the same reason the alert write and its outbox row share
one. There is no path that creates the row and forgets to schedule its history.

Nothing is enqueued on the `already_exists` branch, and that is deliberate rather than an
omission of the `ON CONFLICT` returning no id. An instrument that was already there has a
history and a nightly poll of its own; re-fetching three years because somebody submitted
a form twice would be a cost nobody asked for. If a previous backfill failed, the failure
is a `dead` job with the instrument id in it, which is where an operator should be looking.
"""

from __future__ import annotations

from typing import TypedDict

from psycopg import AsyncConnection

from app.domain import venues as venue_domain
from app.logging_setup import get_logger
from app.providers.finnhub import MAX_SYMBOLS
from app.services.jobs.handlers.backfill_instrument import DEFAULT_YEARS
from app.services.jobs.handlers.backfill_instrument import KIND as BACKFILL_KIND
from app.store import instruments as instrument_store
from app.store import jobs as job_store
from app.tracing import current, new_traceparent

log = get_logger(__name__)

# How many symbols one live feed may carry, by source.
#
# A map rather than one constant, because the cap is a property of the provider's tier
# and the two feeds do not share one -- Binance's combined stream has no equivalent
# limit, which is why it is absent here rather than present with a large number. A
# missing entry means uncapped, and that is the honest encoding: inventing a ceiling for
# a feed that has none would refuse a create for a reason that does not exist.
FEED_CAPS: dict[str, int] = {"finnhub_ws": MAX_SYMBOLS}

# Every way a create can end, as a closed set.
#
# `domain.venues.VENUE_REFUSALS` is spliced in rather than restated, so a rule added
# there cannot arrive here as an outcome nothing has a sentence for -- the same
# arrangement `services/ledger.WRITE_OUTCOMES` has with `ENTRY_REFUSALS`.
CREATED = "created"
ALREADY_EXISTS = "already_exists"
FEED_QUOTA_EXHAUSTED = "feed_quota_exhausted"
SYMBOL_TAKEN_ON_FEED = "symbol_taken_on_feed"
ALREADY_STREAMED = "already_streamed"

CREATE_OUTCOMES = (
    CREATED,
    ALREADY_EXISTS,
    *venue_domain.VENUE_REFUSALS,
    FEED_QUOTA_EXHAUSTED,
    SYMBOL_TAKEN_ON_FEED,
    ALREADY_STREAMED,
)


class VenueOut(TypedDict):
    """One admissible market, as a form needs to render it.

    `stream_src` and `bar_src` travel because the page has a sentence to write with them:
    a new instrument is not live until that streamer restarts, and naming the feed is the
    difference between a caveat and a rumour. They are not a control -- there is no field
    to submit them in, because a caller able to name a source is a caller able to
    contradict the venue.
    """

    exchange: str
    asset_classes: list[str]
    currencies: list[str]
    stream_src: str
    bar_src: str


class VenuesOut(TypedDict):
    venues: list[VenueOut]


DEACTIVATED = "deactivated"
ALREADY_INACTIVE = "already_inactive"
UNKNOWN_INSTRUMENT = "unknown_instrument"

# Its own vocabulary, sharing nothing with `CREATE_OUTCOMES`. Two closed sets over one
# `outcome` string, the split `WRITE_OUTCOMES` / `PROPOSAL_OUTCOMES` / `DECISION_OUTCOMES`
# landed on and `CREATE_OUTCOMES` / `DEACTIVATE_OUTCOMES` repeats for accounts: merging
# them would let the create form render a sentence only a deactivation can produce.
#
# There is no `last_active_instrument` here, and the absence is deliberate. Closing the
# last account is refused because `add_transaction` validates against `accounts_for`,
# so it would break every later entry; deactivating the last instrument breaks nothing --
# the ledger keeps every position, the pages keep rendering them, and the txn form simply
# has nothing to offer, which it already says in its own words.
DEACTIVATE_OUTCOMES = (DEACTIVATED, ALREADY_INACTIVE, UNKNOWN_INSTRUMENT)


class InstrumentDeactivateOut(TypedDict):
    """A 200 with a token, the shape every write on this API uses.

    `symbol` is the instrument's own, echoed on the two branches that found a row, so a
    page can name what it just switched off without holding a second read. `None` on
    `unknown_instrument`, where there is nothing to name.
    """

    outcome: str
    instrument_id: int | None
    symbol: str | None


class InstrumentWriteOut(TypedDict):
    """A 200 with a token, the shape every other write on this API uses.

    `instrument_id` is the identity of the thing that was **asked about**, so it is
    present on `already_exists` too -- a caller that collided still needs to know what
    with. Which is why `backfill_enqueued` is its own field: "an instrument exists" and
    "this call scheduled its history" are different claims, and only the second is about
    what just happened.

    `streamed` says whether a tick alias was granted. `live_after_restart` is the caveat
    that has to travel: the streamer reads its subscription list when it connects, so a
    granted alias does nothing until that process reconnects, and a page showing a new
    holding with no price and no explanation would be reporting a defect.
    """

    outcome: str
    instrument_id: int | None
    backfill_enqueued: bool
    streamed: bool
    live_after_restart: bool


def list_venues() -> VenuesOut:
    """The venues a form may offer, in a stable order.

    Pure and unscoped: which markets this build has a provider for is a property of the
    build, not of a user or of the database. It is an endpoint rather than a literal in
    the page for the `choices` reason -- a hard-coded list in JSX goes stale the day the
    map moves, and the staleness is invisible because the form keeps rendering.
    """
    return {
        "venues": [
            {
                "exchange": venue.exchange,
                "asset_classes": list(venue.asset_classes),
                "currencies": list(venue.currencies),
                "stream_src": venue.stream_src,
                "bar_src": venue.bar_src,
            }
            for venue in (venue_domain.VENUES[name] for name in venue_domain.VENUE_NAMES)
        ]
    }


class AliasConflict(Exception):
    """An alias collision, carrying the outcome token the caller should return.

    An exception rather than a return, because the transaction has to **roll back**: the
    instrument row is already written by the time an alias can collide, and a returned
    refusal would leave it committed with a missing source -- an instrument priced by
    nothing, created by a call that said it had refused. The route catches this and turns
    it back into a 200 with a token, so the wire contract is unchanged and the rollback is
    the only thing the exception is for.
    """

    def __init__(self, outcome: str) -> None:
        super().__init__(outcome)
        self.outcome = outcome


def _refused(outcome: str, instrument_id: int | None = None) -> InstrumentWriteOut:
    return {
        "outcome": outcome,
        "instrument_id": instrument_id,
        "backfill_enqueued": False,
        "streamed": False,
        "live_after_restart": False,
    }


async def create_instrument(
    conn: AsyncConnection,
    *,
    exchange: str,
    display_symbol: str,
    asset_class: str,
    currency: str,
    name: str | None = None,
    streamed: bool = True,
    years: int = DEFAULT_YEARS,
) -> InstrumentWriteOut:
    """Create one instrument, alias it to its venue's sources, and schedule its history.

    Every refusal is a returned token rather than a raise, for the reasons `alerts.py`
    gives at length: the page has to tell them apart, and `check_openapi_drift` guards
    what a handler *declares*, so a branch answered with `problem+json` is absent from
    `openapi.json` and reaches the frontend as `unknown`.

    ## The order of the gates is the order of their cost

    The pure one runs first -- `check_admissible` needs no database, so a create naming
    a venue with no provider is refused before any lookup and independently of whether
    the quota happened to be full. Then the quota, which is one count. Then the row.

    The quota is checked **before** the insert and not after, which is the whole point of
    having it here: the existing check in `providers/finnhub` fires when a connection is
    opened, so a fifty-first alias sits in the table doing nothing until the next
    reconnect and then kills the subscription for all fifty-one. A refusal at write time
    is the only one anybody can act on.

    ## `streamed=False` is an escape and not a downgrade

    A create that asks for a live feed and cannot have one is **refused**; it does not
    quietly get bars only. Silently returning less than was asked for is the
    missing-is-not-zero mistake applied to a write, and the reader would find out weeks
    later from a price that never moves. What `streamed=False` is for is the decision
    migration 025 had to make by hand for `SPY`: a benchmark wants a history and not a
    tick, and spending a capped symbol on a series no page reads is the wrong trade.
    """
    refusal = venue_domain.check_admissible(exchange, asset_class, currency)
    if refusal is not None:
        return _refused(refusal)

    venue = venue_domain.VENUES[exchange]
    if streamed:
        cap = FEED_CAPS.get(venue.stream_src)
        if cap is not None and await instrument_store.alias_count(conn, venue.stream_src) >= cap:
            return _refused(FEED_QUOTA_EXHAUSTED)

    instrument_id = await instrument_store.insert_instrument(
        conn,
        asset_class=asset_class,
        exchange=exchange,
        display_symbol=display_symbol,
        currency=currency,
        name=name,
    )
    if instrument_id is None:
        # Already there. The id is looked up rather than left null, because a caller that
        # collided still has to know what it collided with -- and `is_active` is not
        # filtered, since a deactivated instrument still owns its (venue, symbol) pair.
        existing = await instrument_store.instrument_id_for(
            conn, exchange=exchange, display_symbol=display_symbol
        )
        return _refused(ALREADY_EXISTS, existing)

    for src, provider_symbol in venue_domain.aliases_for(
        exchange, display_symbol, streamed=streamed
    ):
        if not await instrument_store.insert_alias(
            conn, src=src, provider_symbol=provider_symbol, instrument_id=instrument_id
        ):
            # Another instrument already answers to this symbol on this feed. Refused
            # rather than skipped: the primary key is `(src, provider_symbol)`, so
            # carrying on would leave the new instrument with no source on that side --
            # priced by nothing, with the create reporting success. Raising rolls the
            # whole transaction back, which is what makes the refusal true.
            raise AliasConflict(SYMBOL_TAKEN_ON_FEED)

    if streamed:
        # The premise `services/streamer` names and `store/bars` depends on, asserted
        # rather than trusted. Unreachable on this path -- the row was created one
        # statement ago and got exactly one stream alias -- and that is the point: it is
        # cheap, it is the runtime half of a check the contract suite makes against the
        # seed migrations, and the thing it guards against costs nothing visible.
        claimed = await instrument_store.stream_srcs_for(
            conn, instrument_id, sorted(venue_domain.STREAM_SRCS)
        )
        if len(claimed) > 1:
            raise AliasConflict(ALREADY_STREAMED)

    traceparent = current() or new_traceparent()
    job_id = await job_store.enqueue(
        conn,
        BACKFILL_KIND,
        {"instrument_id": instrument_id, "years": years},
        traceparent,
        # The row it is about, which is how the scheduler's one-run-per-bucket rule is
        # written for something with no bucket. `trading_day` stays NULL: nothing waits
        # on this and whether an instrument has a history is not a market question.
        idempotency_key=f"backfill:{instrument_id}",
    )
    log.info(
        "instrument created",
        extra={
            "instrument_id": instrument_id,
            "symbol": display_symbol,
            "exchange": exchange,
            "streamed": streamed,
            "backfill_job_id": job_id,
        },
    )
    return {
        "outcome": CREATED,
        "instrument_id": instrument_id,
        "backfill_enqueued": job_id is not None,
        "streamed": streamed,
        # Not "is it live" -- nothing here can know when the streamer last connected.
        # It is "there is a subscription that has not been picked up yet", which is true
        # the moment a tick alias is written and is what the reader needs told.
        "live_after_restart": streamed,
    }


async def deactivate_instrument(
    conn: AsyncConnection, *, instrument_id: int
) -> InstrumentDeactivateOut:
    """Switch one instrument off, or say why not.

    A read then a write, `services/accounts.deactivate`'s shape: one conditional `UPDATE`
    returning zero rows cannot tell "no such id" from "already off", and those are two
    sentences. Both statements run in the caller's transaction, so the intermediate state
    is not observable.

    ## What this changes, which is more than it looks

    `is_active` had ten readers and no writer, so this is the first time any of those
    filters can be false. Three of them are the point:

    - `aliases_for` **is** the streamer's subscription list, so the socket stops paying
      for a feed nobody reads -- at the next reconnect, because the aliases are read once
      per connection. That is the same limitation `live_after_restart` reports on the way
      in, and it is symmetric on the way out.
    - `ingest_poll` reads the same function per source, so the nightly daily-bar poll
      drops it **immediately**; no reconnect is involved.
    - `active_currencies` narrows the FX poller's pairs, so deactivating the last
      instrument in a currency stops fetching that rate.

    And one that is not obvious: `alias_count` counts with the same `is_active` filter
    `aliases_for` uses, deliberately and by its own docstring, so switching an instrument
    off **frees a slot against the feed's symbol cap**. That is the create door's
    behaviour changing from the deactivate door, which is why both are one row in
    section 8.

    ## What it does not change

    `by_ids` does not filter `is_active` and must not: a position in a delisted
    instrument is still a position, and dropping it would remove a holding the
    transactions say is held. So the holdings page still renders it, priced or refused on
    its own merits. `instrument_id_for` does not filter either, so the (venue, symbol)
    pair stays owned and a create still answers `already_exists`.

    Alert rules on it are **not** dropped from the fan-out. They are evaluated, refused
    as `instrument_inactive`, and the refusal is logged and rendered -- a rule that
    silently never fires cannot be told from one being watched.
    """
    found = await instrument_store.instrument_state(conn, instrument_id=instrument_id)
    if found is None:
        return {"outcome": UNKNOWN_INSTRUMENT, "instrument_id": None, "symbol": None}
    symbol, active = found
    if not active:
        return {"outcome": ALREADY_INACTIVE, "instrument_id": instrument_id, "symbol": symbol}

    switched = await instrument_store.deactivate_instrument(conn, instrument_id=instrument_id)
    if not switched:
        # Another request switched it off between the read and the write.
        # `already_inactive` is the true answer to what this call did, and it is the
        # sentence the pre-check would have produced -- so the race is invisible.
        return {"outcome": ALREADY_INACTIVE, "instrument_id": instrument_id, "symbol": symbol}
    return {"outcome": DEACTIVATED, "instrument_id": instrument_id, "symbol": symbol}
