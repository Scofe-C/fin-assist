"""Switching an instrument off, and the six reads that change when it happens.

`instrument.is_active` had ten readers and **no writer** from migration 002 until this
unit, so every one of those filters had only ever been exercised in the direction where
it was true. This file is the other direction, and it is a contract test rather than a
unit one because the whole point is which SQL a flag changes.

Everything runs inside the rolled-back `conn`, so the development database keeps its
instruments. The consequences are asserted through the store functions the streamer and
the poller actually call, rather than by starting either -- what is being checked is that
those reads answer differently, which is exactly what the two processes consume.

The claim worth the most is the last one: an alert rule on a deactivated instrument is
**still fanned out to** and is refused with a sentence, rather than quietly leaving the
worker's result set. A rule that silently never fires cannot be told from one being
watched.
"""

from __future__ import annotations

import psycopg
import pytest

from app.domain.alert_engine import INSTRUMENT_INACTIVE, evaluability
from app.services.instruments import (
    ALREADY_INACTIVE,
    DEACTIVATE_OUTCOMES,
    DEACTIVATED,
    UNKNOWN_INSTRUMENT,
    deactivate_instrument,
)
from app.store import alerts as alert_store
from app.store import instruments as instrument_store

pytestmark = pytest.mark.asyncio

# Seeded, held, on the crypto feed, and the subject of a seeded alert rule -- which is
# what lets one instrument exercise the subscription list, the poller and the fan-out.
BTC = 2


async def _symbol_of(conn: psycopg.AsyncConnection, instrument_id: int) -> str:
    found = await instrument_store.instrument_state(conn, instrument_id=instrument_id)
    assert found is not None
    return found[0]


async def test_the_three_outcomes(conn: psycopg.AsyncConnection):
    symbol = await _symbol_of(conn, BTC)

    first = await deactivate_instrument(conn, instrument_id=BTC)
    assert first == {"outcome": DEACTIVATED, "instrument_id": BTC, "symbol": symbol}

    # The second call did not do it, and says so rather than reporting success.
    again = await deactivate_instrument(conn, instrument_id=BTC)
    assert again == {"outcome": ALREADY_INACTIVE, "instrument_id": BTC, "symbol": symbol}

    missing = await deactivate_instrument(conn, instrument_id=10_000_000)
    assert missing == {"outcome": UNKNOWN_INSTRUMENT, "instrument_id": None, "symbol": None}

    for outcome in (first, again, missing):
        assert outcome["outcome"] in DEACTIVATE_OUTCOMES


async def test_only_the_statement_that_switched_it_says_it_did(conn: psycopg.AsyncConnection):
    """The store's own claim, which the service's outcomes cannot express.

    `deactivate_instrument` answers True only if **this** statement is what switched it,
    which is what the `AND is_active` in its `WHERE` buys. The service reaches the same
    answer without it, because the pre-read already returned `already_inactive` -- so the
    two guards are redundant in the sequential case and only one of them survives a race,
    where the pre-read says active and another request commits first.

    That race cannot be driven from a test on one rolled-back connection, so this asserts
    the property the conditional write exists for rather than the situation it is for.
    Without it, dropping the condition changes no test at all.
    """
    assert await instrument_store.deactivate_instrument(conn, instrument_id=BTC) is True
    assert await instrument_store.deactivate_instrument(conn, instrument_id=BTC) is False


async def test_it_leaves_the_subscription_list_and_frees_a_cap_slot(
    conn: psycopg.AsyncConnection,
):
    """`aliases_for` **is** what the streamer subscribes to, and `alias_count` is the
    cap counter that has to agree with it.

    The freed slot is the consequence nobody would look for: `alias_count` counts with
    the same `is_active` filter, deliberately and by its own docstring, so switching an
    instrument off changes what the **create** door will accept. Two doors, one counter.
    """
    src = "binance"
    before = await instrument_store.aliases_for(conn, src)
    assert BTC in before.values()
    assert await instrument_store.alias_count(conn, src) == len(before)

    await deactivate_instrument(conn, instrument_id=BTC)

    after = await instrument_store.aliases_for(conn, src)
    assert BTC not in after.values()
    assert len(after) == len(before) - 1
    assert await instrument_store.alias_count(conn, src) == len(after)


async def test_the_pipeline_stops_recognising_its_ticks(conn: psycopg.AsyncConnection):
    """`active_exchanges` is the id set `TickPipeline` checks a tick against.

    It refreshes on a timer rather than per connection, so this one takes effect within
    `INSTRUMENT_REFRESH` while the socket keeps delivering until it reconnects. Both
    halves are true at once and neither is a defect: the ticks are counted as
    `unknown_instrument` and dropped.
    """
    assert BTC in await instrument_store.active_exchanges(conn)
    await deactivate_instrument(conn, instrument_id=BTC)
    assert BTC not in await instrument_store.active_exchanges(conn)


async def test_it_leaves_the_catalogue_the_transaction_form_offers(
    conn: psycopg.AsyncConnection,
):
    """Offering a delisted instrument to buy is offering a control that cannot succeed."""
    assert any(i.id == BTC for i in await instrument_store.active_instruments(conn))
    await deactivate_instrument(conn, instrument_id=BTC)
    assert not any(i.id == BTC for i in await instrument_store.active_instruments(conn))


async def test_the_position_and_the_symbol_both_survive(conn: psycopg.AsyncConnection):
    """The half of the decision that is about **not** hiding anything.

    `by_ids` never filtered, so a holding stays a holding. `resolve_symbols` stopped
    filtering with this unit, and had it not, `/holdings/{symbol}` would answer
    `unknown_symbol` -- "an instrument this deployment has never had" -- about something
    the ledger says is held, while `/holdings` went on listing it and linking there.
    """
    symbol = await _symbol_of(conn, BTC)
    await deactivate_instrument(conn, instrument_id=BTC)

    held = await instrument_store.by_ids(conn, [BTC])
    assert BTC in held
    assert held[BTC].is_active is False

    resolved = await instrument_store.resolve_symbols(conn, [symbol])
    assert resolved[symbol].id == BTC
    assert resolved[symbol].is_active is False

    # And the (venue, symbol) pair stays owned, so a create still collides.
    assert (
        await instrument_store.instrument_id_for(
            conn, exchange=held[BTC].exchange, display_symbol=symbol
        )
        == BTC
    )


async def test_a_rule_on_it_is_still_fanned_out_to_and_is_refused_with_a_reason(
    conn: psycopg.AsyncConnection,
):
    """The decision this unit turns on.

    The three fan-out queries used to join `AND i.is_active`, so deactivating an
    instrument removed its rules from the worker's result set: evaluation stopped, the
    state machine froze at whatever it last was, and `get_alerts` kept listing the rule
    because it is rule-first. Nothing said anything.

    Now the pair is still produced, carries the flag, and `evaluability` turns it into a
    verdict that has a log line and a sentence on the page.
    """
    before = [t for t in await alert_store.minute_rule_targets(conn) if t.instrument_id == BTC]
    assert before, "the seed no longer has a minute rule on BTCUSDT; pick another subject"
    assert all(t.is_active for t in before)

    await deactivate_instrument(conn, instrument_id=BTC)

    after = [t for t in await alert_store.minute_rule_targets(conn) if t.instrument_id == BTC]
    assert len(after) == len(before), "the rule left the fan-out; that is the silent failure"
    assert all(t.is_active is False for t in after)

    # And the page's own fan-out agrees with the worker's, which it has to: one decides
    # what is listed and the other what is evaluated.
    listed = [i for i in await alert_store.t1_instruments(conn, 1) if i.instrument_id == BTC]
    assert len(listed) == 1
    assert listed[0].is_active is False

    target = after[0]
    assert (
        evaluability(
            "drawdown_from_ref", "prev_close", "covered", instrument_active=target.is_active
        )
        == INSTRUMENT_INACTIVE
    )


async def test_its_alerts_url_still_resolves(conn: psycopg.AsyncConnection):
    """A rule that is still listed has to still be addressable.

    `t1_instrument_id` backs the `/alerts` detail URL and the acknowledgement. Had
    it kept its filter, the row would render, link to itself, and resolve to nothing --
    a tab stop whose activation does nothing, which this codebase refuses elsewhere.
    """
    symbol = await _symbol_of(conn, BTC)
    await deactivate_instrument(conn, instrument_id=BTC)
    assert await alert_store.t1_instrument_id(conn, user_id=1, symbol=symbol) == BTC
