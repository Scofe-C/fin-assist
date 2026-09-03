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
    EVALUABILITY_VERDICTS,
    EVALUATED,
    EVALUATED_REFERENCES,
    INSTRUMENT_INACTIVE,
    NO_CALENDAR_FOR_DAY,
    NO_METRIC_EVALUATOR,
    NO_REFERENCE_EVALUATOR,
    NO_TYPE_EVALUATOR,
    NOT_FIRING,
    PORTFOLIO_SCOPED_TYPES,
    REFERENCE_NEEDS_CLOCK,
    InvalidRuleError,
    State,
    Status,
    acknowledge,
    capability,
    evaluability,
    fans_out_over_instruments,
)
from app.domain.market_clock import (
    BEFORE_VALID_FROM,
    BEYOND_VALID_THROUGH,
    COVERED,
    NO_CALENDAR_FOR_EXCHANGE,
)

DAY = date(2026, 8, 18)

# Every answer `market_clock.covers` can give, as inputs to the verdict.
CALENDAR_COVERAGE_INPUTS = (
    COVERED,
    NO_CALENDAR_FOR_EXCHANGE,
    BEFORE_VALID_FROM,
    BEYOND_VALID_THROUGH,
)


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
    assert capability("drawdown_from_ref", "prev_close") == EVALUATED
    assert capability("drawdown_from_ref", "day_open") == EVALUATED
    assert capability("drawdown_from_ref", "cost_basis") == EVALUATED


@pytest.mark.parametrize("kind", ["vol_normalized_drop", "limit_proximity"])
def test_the_other_rule_types_have_no_evaluator(kind: str):
    """`page-alerts.md`'s acceptance criterion 3, at the layer that decides it.

    The spec's own list omits `limit_proximity` and includes `trailing_high_n`, which
    is a *reference* of `drawdown_from_ref` and not a type at all. Both of these are
    recognised by the schema and evaluated by nothing.

    `metric_threshold` was the third member of this list until Unit 27 gave it an
    evaluator. It is now refused on its *metric* or not at all, which is a different
    sentence and a different fix -- see the tests below.
    """
    assert capability(kind, None) == NO_TYPE_EVALUATOR


def test_a_portfolio_scoped_rule_is_asked_about_its_metric_not_its_reference():
    """The type-before-reference ordering, one branch further in.

    A `metric_threshold` spec carries `metric` and no `ref` at all. Asking about the
    reference would report a missing reference for a rule that has none -- the exact
    mistake `vol_normalized_drop` motivates one level up. So the reference is never
    consulted, and passing a perfectly good one changes nothing.
    """
    assert capability("metric_threshold", None, "top1_weight") == EVALUATED
    assert capability("metric_threshold", "prev_close", "top1_weight") == EVALUATED
    assert capability("metric_threshold", None, None) == NO_METRIC_EVALUATOR
    # And the inversion is visible: were the reference asked about, a metric rule
    # with no ref would come back as a reference problem.
    assert capability("metric_threshold", None, None) != NO_REFERENCE_EVALUATOR


@pytest.mark.parametrize("metric", ["beta_vs_benchmark", "benchmark_sigma_percentile"])
def test_a_benchmark_metric_has_no_evaluator_because_nothing_computes_one(metric: str):
    """Two of `PORTFOLIO_METRICS`' eight, refused for a reason data cannot fix.

    Nothing in `risk_model` computes either figure -- both refusals are unconditional
    literals. That makes this a *code* verdict rather than a data one, which is why it
    belongs here at all: `capability` must not move when the data moves. Unit 34 is the
    proof of that rather than a counterexample to it. It gave `SPY` an `alpaca` alias
    and three years of both adjustment series, and this test did not change.
    """
    assert capability("metric_threshold", None, metric) == NO_METRIC_EVALUATOR


def test_an_unknown_metric_is_refused_rather_than_assumed():
    """The same direction as `fans_out_over_instruments` defaulting to fan-out.

    A metric nobody has written an estimator for must not be evaluated on the
    strength of being spelled plausibly -- a rule that silently never fires is
    indistinguishable from a rule that is being watched.
    """
    assert capability("metric_threshold", None, "sharpe_ratio") == NO_METRIC_EVALUATOR
    assert capability("metric_threshold", None, "") == NO_METRIC_EVALUATOR


def test_the_type_is_asked_about_before_the_reference():
    """Order, and it is the same reason `fold_effect` tests reversal first.

    `vol_normalized_drop` carries no `ref` field at all, so asking about the
    reference first would report a missing *reference* for a rule whose reference is
    not the problem -- sending somebody to pick one for a rule nothing can evaluate
    whatever they pick.
    """
    assert capability("vol_normalized_drop", None) == NO_TYPE_EVALUATOR
    # And the inversion is visible: with the order swapped this would be
    # `no_reference_evaluator`, which is a different sentence and a different fix.
    assert capability("vol_normalized_drop", None) != (NO_REFERENCE_EVALUATOR)


@pytest.mark.parametrize("ref", ["trailing_high_n", None, "nonsense"])
def test_an_unimplemented_reference_is_its_own_refusal(ref: str | None):
    """A different fix from a missing type: the type works, this reference does not.

    `trailing_high_n` is the last one, and it is collectable work -- a missing type
    evaluator is a module that does not exist. `cost_basis` left this list when the
    account dimension landed, which is the same unit: it is the one reference whose
    answer depends on which account the rule is about.
    """
    assert capability("drawdown_from_ref", ref) == (NO_REFERENCE_EVALUATOR)


def test_capability_knows_nothing_about_calendars():
    """The property that lets a caller read this before it reads anything else.

    `capability` answers from the rule alone. It took an `exchange_is_continuous`
    bool until Unit 26a-2 and now takes nothing venue-shaped at all, because
    coverage is a property of the (exchange, day) pair rather than of the rule --
    and a verdict that moved with a captured artefact and today's date would stop
    being "what the code can do".
    """
    for reference in EVALUATED_REFERENCES:
        assert capability("drawdown_from_ref", reference) == EVALUATED


def test_a_venue_with_no_calendar_is_a_different_refusal_from_a_horizon_reached():
    """Two refusals, two fixes, and they must not collapse into one.

    `no_calendar_for_exchange` means add the venue to the capture -- XSHE is the
    live case, and no amount of re-running fixes it. `beyond_valid_through` means
    re-run the capture that exists. Sending somebody to do one when they needed
    the other is the same class of mistake as `1H` and `1D` sharing one sentence.
    """
    evaluated = ("drawdown_from_ref", "day_open")
    assert evaluability(*evaluated, NO_CALENDAR_FOR_EXCHANGE, instrument_active=True) == (
        REFERENCE_NEEDS_CLOCK
    )
    assert evaluability(*evaluated, BEYOND_VALID_THROUGH, instrument_active=True) == (
        NO_CALENDAR_FOR_DAY
    )
    assert evaluability(*evaluated, BEFORE_VALID_FROM, instrument_active=True) == (
        NO_CALENDAR_FOR_DAY
    )
    assert evaluability(*evaluated, COVERED, instrument_active=True) == EVALUATED


def test_the_reference_is_asked_about_before_the_calendar():
    """`trailing_high_n` is refused on every venue, so no venue may be blamed for it.

    Reaching the calendar test would report `reference_needs_clock` -- "get a
    calendar for this exchange" -- for a reference that would still be
    unimplemented on a fully covered venue. One says wait for a capture, the other
    says wait for different work. This is the ordering `evaluability` exists to
    hold in one place instead of in both callers.
    """
    assert (
        evaluability(
            "drawdown_from_ref",
            "trailing_high_n",
            NO_CALENDAR_FOR_EXCHANGE,
            instrument_active=True,
        )
        == NO_REFERENCE_EVALUATOR
    )
    assert (
        evaluability("vol_normalized_drop", None, NO_CALENDAR_FOR_EXCHANGE, instrument_active=True)
        == NO_TYPE_EVALUATOR
    )


def test_the_calendar_gates_every_reference_and_not_just_day_open():
    """`prev_close` used to be exempt, and that exemption was wrong.

    It reads `close_before(instrument, trading_day)`, and the trading day is
    exactly what an uncovered venue cannot supply -- `alert_state.trading_day` is
    NOT NULL and the state machine rolls over on it. A rule evaluated without one
    would have to invent a day, which is the stand-in this unit removes.
    """
    assert (
        evaluability(
            "drawdown_from_ref", "prev_close", NO_CALENDAR_FOR_EXCHANGE, instrument_active=True
        )
        == REFERENCE_NEEDS_CLOCK
    )
    assert (
        evaluability("drawdown_from_ref", "prev_close", COVERED, instrument_active=True)
        == EVALUATED
    )


def test_every_coverage_token_maps_to_a_verdict():
    """A coverage token added to `market_clock` and forgotten here is a `KeyError`
    inside the evaluation loop. Asserted as a set rather than trusted to a lookup
    that only the uncommon branches reach."""
    from app.domain.alert_engine import CALENDAR_VERDICTS
    from app.domain.market_clock import CALENDAR_COVERAGE

    assert set(CALENDAR_VERDICTS) | {COVERED} == set(CALENDAR_COVERAGE)


def test_every_verdict_is_a_member_of_the_closed_set():
    """`EVALUABILITY_VERDICTS` is what the frontend's catalogue is keyed on.

    A verdict outside it renders as a key on the page, because `capabilityKey` falls
    back rather than throwing. Asserted over a spread of inputs rather than by reading
    the source, which is the `tokens.test.ts` habit.

    Driven through `evaluability` rather than `capability`, because two of the six
    members are produced by the calendar half and no amount of rule input reaches
    them. Both directions still: a member nothing produces is a token the page can
    render and nothing can cause.

    Two comprehensions rather than one, because `evaluability` refuses a fabricated
    coverage token for a portfolio-scoped rule -- so the instrument-scoped sweep
    passes a coverage and the portfolio sweep passes None. Collapsing them would
    mean handing one of the two a value it is not allowed to have, which is the
    thing the assertion inside `evaluability` exists to prevent. `instrument_active`
    is the second half of that same iff and sweeps both ways on the first.

    The set is `EVALUABILITY_VERDICTS` and **not** `CAPABILITIES`: `instrument_inactive`
    is reachable here and from `capability` never, because it is about a column rather
    than about what the codebase has written.
    """
    instrument_scoped = {
        evaluability(kind, ref, coverage, metric, instrument_active=active)
        for kind in (None, "", "drawdown_from_ref", "vol_normalized_drop")
        for ref in (None, "prev_close", "day_open", "cost_basis", "trailing_high_n")
        for coverage in CALENDAR_COVERAGE_INPUTS
        for metric in (None, "top1_weight")
        for active in (True, False)
    }
    portfolio_scoped = {
        evaluability(kind, ref, None, metric, instrument_active=None)
        for kind in PORTFOLIO_SCOPED_TYPES
        for ref in (None, "prev_close")
        for metric in (None, "top1_weight", "beta_vs_benchmark", "sharpe_ratio")
    }
    seen = instrument_scoped | portfolio_scoped
    assert seen <= set(EVALUABILITY_VERDICTS)
    assert seen == set(EVALUABILITY_VERDICTS)
    # And the two tuples are not the same tuple. `capability` is a decision table over
    # what the codebase has written and cannot move without a deploy, which is what lets
    # a caller read it before it reads anything else; `instrument_inactive` is about a
    # column. Folding it in would make a verdict depend on the contents of a table --
    # the failure `docs/LESSONS.md` records, when a rule came back `unsupported` or
    # `INSUFFICIENT_DATA` depending on whether a price happened to be in Redis.
    assert INSTRUMENT_INACTIVE not in CAPABILITIES
    assert set(EVALUABILITY_VERDICTS) - set(CAPABILITIES) == {INSTRUMENT_INACTIVE}
    assert set(
        capability(k, r, m)
        for k in ("drawdown_from_ref", "metric_threshold", None)
        for r in (None, "prev_close", "trailing_high_n")
        for m in (None, "hhi", "beta_vs_benchmark")
    ) <= set(CAPABILITIES)


def test_a_switched_off_instrument_is_refused_after_the_code_and_before_the_calendar():
    """Three orderings, and each one blames the right thing.

    A rule this build cannot evaluate on any instrument is refused on its **type** even
    when the instrument is also off -- otherwise switching it back on would produce a
    rule that still does nothing, with the sentence now gone.

    A rule that could be evaluated is refused on the **instrument** even when the venue
    has no calendar, because a deactivated instrument is not being fetched at all and
    "needs a trading calendar" would send somebody to capture a calendar for a feed
    nobody is reading.
    """
    off = {"instrument_active": False}
    assert evaluability("vol_normalized_drop", None, COVERED, **off) == NO_TYPE_EVALUATOR
    assert (
        evaluability("drawdown_from_ref", "trailing_high_n", COVERED, **off)
        == NO_REFERENCE_EVALUATOR
    )
    assert (
        evaluability("drawdown_from_ref", "prev_close", NO_CALENDAR_FOR_EXCHANGE, **off)
        == INSTRUMENT_INACTIVE
    )
    assert evaluability("drawdown_from_ref", "prev_close", COVERED, **off) == INSTRUMENT_INACTIVE
    # And switching it on changes nothing else.
    assert (
        evaluability("drawdown_from_ref", "prev_close", COVERED, instrument_active=True)
        == EVALUATED
    )


def test_an_instrument_scoped_rule_must_be_told_whether_its_instrument_is_on():
    """The same iff the calendar answer obeys, and for the same reason.

    A default of `True` would report a switched-off instrument as evaluable -- an absent
    marker read as a value, which this project has paid for twice. A portfolio-scoped
    rule has no instrument, so a bool there would be a claim about a row that does not
    exist.
    """
    with pytest.raises(InvalidRuleError):
        evaluability("drawdown_from_ref", "prev_close", COVERED)
    with pytest.raises(InvalidRuleError):
        evaluability("metric_threshold", None, None, "hhi", instrument_active=True)


def test_a_portfolio_scoped_rule_is_never_asked_about_a_calendar():
    """A portfolio spans venues, so there is no venue to ask about.

    The same reason `get_risk_metrics` dates its window with the venue-agnostic
    `settled_utc_day` rather than `last_settled_session`. Both halves are asserted:
    a portfolio rule evaluates with no coverage at all, and handing it one is
    refused rather than quietly ignored -- a fabricated `covered` would have read as
    a claim about a venue the portfolio does not have.
    """
    assert evaluability("metric_threshold", None, None, "hhi") == EVALUATED
    for coverage in CALENDAR_COVERAGE_INPUTS:
        with pytest.raises(InvalidRuleError):
            evaluability("metric_threshold", None, coverage, "hhi", instrument_active=None)


def test_an_instrument_scoped_rule_must_be_given_a_calendar_answer():
    """The other half of the same iff, and the one a forgetful caller hits.

    Omitting the coverage for a rule that has a venue would skip the calendar
    question entirely and report a rule on an uncovered exchange as evaluable --
    silently, and only on the venues nobody tests.
    """
    with pytest.raises(InvalidRuleError):
        evaluability("drawdown_from_ref", "prev_close", None)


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
