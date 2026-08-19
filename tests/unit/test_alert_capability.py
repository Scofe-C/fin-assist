"""`capability`, `fans_out_over_instruments` and `acknowledge`. Pure, no database.

These three moved into `domain/` in Unit 18 and the reason is the same in all three
cases: each was a decision the page has to render and none of them was reachable by a
test. `capability` lived as three `return None` branches inside `services/alerts._read`,
which does I/O; the fan-out was implied by a `JOIN` in SQL; and `ACKED` had no producer
anywhere in the codebase, so `decide`'s own branch for it was unreachable in production.

`vitest.config.ts` is node-only and `_read` needs Redis, so before this the only way to
see any of it was to run the worker and read a log line.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.domain.alert_engine import (
    ACK_OUTCOMES,
    ACKNOWLEDGED,
    ALREADY_ACKNOWLEDGED,
    CAPABILITIES,
    EVALUATED,
    NO_REFERENCE_EVALUATOR,
    NO_TYPE_EVALUATOR,
    NOT_FIRING,
    PORTFOLIO_SCOPED_TYPES,
    REFERENCE_NEEDS_CLOCK,
    State,
    Status,
    acknowledge,
    capability,
    fans_out_over_instruments,
)

DAY = date(2026, 8, 18)


def status(state: State, before: State | None = None) -> Status:
    return Status(trading_day=DAY, state=state, state_before_insufficient=before)


# -- capability --------------------------------------------------------------


def test_the_one_evaluated_pairing_is_evaluated():
    """The boring half, and it is the half that breaks.

    Every other test here asserts a refusal, so a `capability` that returned
    `no_type_evaluator` unconditionally would pass all of them -- and the page would
    then report the one rule this deployment actually evaluates as having no
    evaluator. Unit 10 paid for exactly this shape twice.
    """
    assert capability("drawdown_from_ref", "prev_close", exchange_is_continuous=False) == EVALUATED
    assert capability("drawdown_from_ref", "day_open", exchange_is_continuous=True) == EVALUATED


@pytest.mark.parametrize("kind", ["vol_normalized_drop", "limit_proximity", "metric_threshold"])
def test_the_three_other_rule_types_have_no_evaluator(kind: str):
    """`page-alerts.md`'s acceptance criterion 3, at the layer that decides it.

    The spec's own list omits `limit_proximity` and includes `trailing_high_n`, which
    is a *reference* of `drawdown_from_ref` and not a type at all. All three of these
    are recognised by the schema and evaluated by nothing.
    """
    assert capability(kind, None, exchange_is_continuous=True) == NO_TYPE_EVALUATOR


def test_the_type_is_asked_about_before_the_reference():
    """Order, and it is the same reason `fold_effect` tests reversal first.

    `vol_normalized_drop` carries no `ref` field at all, so asking about the
    reference first would report a missing *reference* for a rule whose reference is
    not the problem -- sending somebody to pick one for a rule nothing can evaluate
    whatever they pick.
    """
    assert capability("vol_normalized_drop", None, exchange_is_continuous=True) == NO_TYPE_EVALUATOR
    # And the inversion is visible: with the order swapped this would be
    # `no_reference_evaluator`, which is a different sentence and a different fix.
    assert capability("vol_normalized_drop", None, exchange_is_continuous=True) != (
        NO_REFERENCE_EVALUATOR
    )


@pytest.mark.parametrize("ref", ["cost_basis", "trailing_high_n", None, "nonsense"])
def test_an_unimplemented_reference_is_its_own_refusal(ref: str | None):
    """A different fix from a missing type: the type works, this reference does not.

    `cost_basis` needs the ledger wired into the engine and `trailing_high_n` needs N
    days of `daily_bar`. Both are collectable work; a missing type evaluator is a
    module that does not exist.
    """
    assert capability("drawdown_from_ref", ref, exchange_is_continuous=True) == (
        NO_REFERENCE_EVALUATOR
    )


def test_the_reference_is_asked_about_before_the_exchange():
    """`cost_basis` is refused on every venue, so the venue must not be blamed.

    Reaching the exchange test would report `reference_needs_clock` -- "this needs
    market_clock" -- for a reference that would still be unimplemented after
    market_clock landed. One says wait for a module, the other says wait for
    different work.
    """
    assert capability("drawdown_from_ref", "cost_basis", exchange_is_continuous=False) == (
        NO_REFERENCE_EVALUATOR
    )


def test_day_open_is_refused_where_the_day_has_sessions_and_allowed_where_it_does_not():
    """Both directions, because a refusal that always fires is not a refusal.

    This is the one verdict that depends on the **instrument** rather than on the
    rule, which is why the verdict is computed per (rule, instrument) pair: one
    `day_open` rule is evaluated on BTCUSDT and refused on AAPL in the same breath,
    and a per-rule answer would have to pick one of them and be wrong about the other.
    """
    assert capability("drawdown_from_ref", "day_open", exchange_is_continuous=False) == (
        REFERENCE_NEEDS_CLOCK
    )
    assert capability("drawdown_from_ref", "day_open", exchange_is_continuous=True) == EVALUATED


def test_prev_close_does_not_care_about_sessions():
    """The negative half of the rule above: only `day_open` is session-sensitive.

    A guard that refused every rule on a session-based exchange would pass the test
    above and would report the one rule this deployment evaluates -- a `prev_close`
    drawdown -- as needing market_clock.
    """
    assert capability("drawdown_from_ref", "prev_close", exchange_is_continuous=False) == EVALUATED


def test_every_verdict_is_a_member_of_the_closed_set():
    """`CAPABILITIES` is what the frontend's catalogue is keyed on.

    A verdict outside it renders as a key on the page, because `capabilityKey` falls
    back rather than throwing. Asserted over a spread of inputs rather than by reading
    the source, which is the `tokens.test.ts` habit.
    """
    seen = {
        capability(kind, ref, exchange_is_continuous=continuous)
        for kind in (None, "", "drawdown_from_ref", "vol_normalized_drop", "metric_threshold")
        for ref in (None, "prev_close", "day_open", "cost_basis", "trailing_high_n")
        for continuous in (True, False)
    }
    assert seen <= set(CAPABILITIES)
    # And every member is reachable, or the set carries a token nothing produces.
    assert seen == set(CAPABILITIES)


# -- the fan-out -------------------------------------------------------------


def test_a_portfolio_scoped_rule_does_not_fan_out():
    """One row with no instrument, not one row per holding.

    `alert_state`'s `UNIQUE NULLS NOT DISTINCT` exists for precisely this row. Fanning
    it out would put ten identical rows on the page for a rule that is evaluated once.
    """
    for kind in PORTFOLIO_SCOPED_TYPES:
        assert not fans_out_over_instruments(kind)


def test_everything_else_fans_out_including_an_unknown_type():
    """An unrecognised type fans out, which is the direction that cannot mislabel.

    Shown once per holding it is noisy; shown once with no symbol it would claim to be
    portfolio-wide, asserting a scope nobody wrote. Same reasoning as `MARKET_SOURCES`
    being an allowlist: over-warning is the safe half.
    """
    assert fans_out_over_instruments("drawdown_from_ref")
    assert fans_out_over_instruments("vol_normalized_drop")
    assert fans_out_over_instruments(None)
    assert fans_out_over_instruments("something-nobody-has-written")


# -- acknowledge -------------------------------------------------------------


def test_firing_becomes_acked_and_reports_the_transition():
    assert acknowledge(status(State.FIRING)).outcome == ACKNOWLEDGED
    assert acknowledge(status(State.FIRING)).status.state is State.ACKED
    assert acknowledge(status(State.FIRING)).from_state is State.FIRING
    assert acknowledge(status(State.FIRING)).transitioned


def test_acking_twice_writes_nothing_the_second_time():
    """The idempotency story, and it is a property of `from_state` rather than of a flag.

    `alert_event` is append-only and the job runtime is at-least-once, so a second row
    would be an audit log asserting two acknowledgements where a reader pressed once --
    and an append-only table has no correcting record for that. The caller writes an
    event only when `transitioned`, so this one assertion is the whole guarantee.
    """
    once = acknowledge(status(State.FIRING))
    twice = acknowledge(once.status)
    assert twice.outcome == ALREADY_ACKNOWLEDGED
    assert not twice.transitioned
    assert twice.status == once.status, "and the state is not rewritten either"


def test_acking_a_blind_alert_that_was_firing_moves_the_snapshot():
    """The state the seeded development rule spends most of its life in.

    `INSUFFICIENT_DATA` is absorbing and carries the state it came from, so an alert
    that fired and then went blind still has FIRING in `state_before_insufficient` --
    and on recovery `decide` returns there and renotifies past the cooldown. Refusing
    the ack would take the button away from somebody who has just been mailed about a
    real firing, and then mail them again.

    The **visible** state is deliberately unchanged: the data really is still missing,
    and moving it to ACKED would claim we can see a price we cannot.
    """
    result = acknowledge(status(State.INSUFFICIENT_DATA, State.FIRING))
    assert result.outcome == ACKNOWLEDGED
    assert result.status.state is State.INSUFFICIENT_DATA
    assert result.status.state_before_insufficient is State.ACKED
    assert result.transitioned, "there has to be an audit trace of the acknowledgement"


def test_a_blind_alert_that_was_not_firing_has_nothing_to_acknowledge():
    """And the reason names the snapshot, so the page never has to guess which it met."""
    result = acknowledge(status(State.INSUFFICIENT_DATA, State.PENDING))
    assert result.outcome == NOT_FIRING
    assert not result.transitioned
    assert "PENDING" in result.reason


@pytest.mark.parametrize("state", [State.OK, State.PENDING, State.RESOLVED])
def test_no_other_state_can_be_acknowledged(state: State):
    """One answer rather than three, because the remedy is identical.

    The reason names the state, which is what keeps `not_firing` from being the
    collapse this project forbids: the token is one because the fix is one, and the
    sentence is different because the situation is.
    """
    result = acknowledge(status(state))
    assert result.outcome == NOT_FIRING
    assert not result.transitioned
    assert state.value in result.reason


def test_every_outcome_is_a_member_of_the_closed_set():
    outcomes = {
        acknowledge(status(state, before)).outcome
        for state in State
        for before in (None, State.FIRING, State.PENDING)
    }
    assert outcomes == set(ACK_OUTCOMES), "reachable and closed, in both directions"
