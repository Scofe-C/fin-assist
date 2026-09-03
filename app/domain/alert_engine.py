"""The alert state machine. Pure, zero I/O.

The transition table is the contract (Block 02 section 5). Everything here is a
function of three values -- the rule, the state we last persisted, and one
reading -- so the whole machine is testable without a database, a clock, or a
price feed.

Two properties are worth stating before the code, because both are easy to
break by accident and neither is obvious from reading the transitions:

**The sustain test is a timestamp comparison, never a counter.** `PENDING`
becomes `FIRING` when `reading.at - condition_met_since >= sustain_seconds`. That
is what makes the evaluation cadence a pure performance dial: evaluating every
30, 60 or 120 seconds must produce the same transitions from the same price
history. If a cadence change ever changes alerting behaviour, that is a bug, and
`tests/unit/test_alert_engine.py` asserts it directly by replaying one series at
three cadences.

**`INSUFFICIENT_DATA` is an absorbing state, not an error state.** Entering it
snapshots the state we came from and leaves `condition_met_since` untouched;
recovery returns to the snapshot rather than resetting to `OK`. Without that, one
provider blip throws away an entire `PENDING` timer and the sustain window
restarts from zero.

The known gap in that choice, recorded rather than patched: because the timer is
frozen rather than reset, an outage spanning the sustain window lets the window
elapse over time nobody observed. The reading on recovery must still meet the
condition for `PENDING` to survive, so the sequence needed to fire wrongly is
"condition met, long outage, condition still met" -- which is a real alert with
an unverified middle, not a false one. Inventing a rule for it (reset the timer
if the outage exceeded some fraction of the window) would be policy the design
does not have. `alert_event` records the `INSUFFICIENT_DATA` round trip, so the
gap is at least visible after the fact.

## One comparison direction

The engine only ever asks `severity >= threshold`. `severity` is normalised so
that **larger is worse**, and the normalisation happens in the caller, not here.
A drawdown is already in that form. A future `metric_threshold` rule with a `lt`
comparator (Block 07) negates both sides before calling.

This is the same discipline as `domain/money.py`: one direction, established at
one boundary, rather than a comparator enum threaded through every branch. It
also means `alert_state.last_notified_metric` and `alert_event.observed_metric`
store the normalised number, so a stored value and a threshold are always
directly comparable.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from app.domain import market_clock


class InvalidRuleError(ValueError):
    """A rule that must not be evaluated."""


class State(StrEnum):
    """The six states. Values match the CHECK constraint on `alert_state`."""

    OK = "OK"
    PENDING = "PENDING"
    FIRING = "FIRING"
    ACKED = "ACKED"
    RESOLVED = "RESOLVED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True, slots=True)
class Rule:
    """The part of `alert_rule.spec` the state machine actually reads.

    Deliberately not the whole spec: which reference price a drawdown is
    measured against, or which metric a threshold rule watches, decides how
    `severity` is computed and is none of this module's business. Keeping the
    engine's input this narrow is what lets one machine serve both
    `evaluate_alerts` and Block 07's `evaluate_trend_alerts`.
    """

    threshold: Decimal
    hysteresis: Decimal
    sustain_seconds: int
    cooldown_minutes: int
    max_per_trading_day: int
    renotify_on_worsening_by: Decimal | None = None

    def __post_init__(self) -> None:
        # Enforced here as well as in the JSON Schema, because the schema
        # guards what is written and this guards what is evaluated -- and a
        # rule row predating a schema change reaches the second, not the first.
        if self.hysteresis <= 0:
            raise InvalidRuleError(
                f"hysteresis must be greater than zero, got {self.hysteresis}. "
                "Without it a value oscillating on the threshold flaps between "
                "FIRING and RESOLVED."
            )
        if self.sustain_seconds < 0:
            raise InvalidRuleError(f"sustain_seconds must not be negative: {self.sustain_seconds}")
        if self.cooldown_minutes < 0:
            raise InvalidRuleError(
                f"cooldown_minutes must not be negative: {self.cooldown_minutes}"
            )
        if self.max_per_trading_day < 1:
            raise InvalidRuleError(
                f"max_per_trading_day must be at least 1: {self.max_per_trading_day}"
            )
        if self.renotify_on_worsening_by is not None and self.renotify_on_worsening_by <= 0:
            raise InvalidRuleError(
                f"renotify_on_worsening_by must be greater than zero when set: "
                f"{self.renotify_on_worsening_by}"
            )


@dataclass(frozen=True, slots=True)
class Reading:
    """What the evaluator managed to compute for one rule at one instant.

    `severity is None` is the *only* way to say "cannot be computed", and it is
    never a zero or a fallback number. A cold Redis, a quote older than the
    alert-side threshold in `domain/staleness.py`, and a missing reference price
    all arrive here the same way -- and all of them freeze the machine rather
    than moving it.
    """

    at: datetime
    trading_day: date
    severity: Decimal | None
    price: Decimal | None = None
    unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if self.at.tzinfo is None:
            raise InvalidRuleError(f"reading.at must be tz-aware: {self.at!r}")


@dataclass(frozen=True, slots=True)
class Status:
    """The `alert_state` row, minus its keys. What the machine reads and writes."""

    trading_day: date
    state: State = State.OK
    state_before_insufficient: State | None = None
    condition_met_since: datetime | None = None
    fire_count_today: int = 0
    last_fired_at: datetime | None = None
    last_notified_metric: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Decision:
    """What one evaluation concluded.

    `from_state` is set only when a transition happened, and it is what makes an
    `alert_event` row; `notify` is what makes an `outbox` row. They are separate
    because two cases need them apart: a `FIRING -> FIRING` renotification is a
    mail with no state change to record beyond the event itself, and a
    `PENDING -> FIRING` that hits the daily cap is a real state change that must
    not send mail. Suppressing the mail by suppressing the transition would make
    `alert_state` lie about what the price is doing.
    """

    status: Status
    from_state: State | None
    notify: bool
    reason: str

    @property
    def transitioned(self) -> bool:
        return self.from_state is not None


def drawdown_from(reference: Decimal, price: Decimal) -> Decimal:
    """Severity for a `drawdown_from_ref` rule: how far below `reference`.

    Positive means below, so it is already normalised the way `decide` wants.
    A price above the reference gives a negative severity rather than a clamped
    zero -- clamping would make "recovered well past the reference" and "exactly
    at the reference" the same number, and the hysteresis band is measured in
    exactly that region.
    """
    if not reference.is_finite() or reference <= 0:
        raise InvalidRuleError(f"reference price must be finite and positive: {reference!r}")
    if not price.is_finite() or price <= 0:
        raise InvalidRuleError(f"price must be finite and positive: {price!r}")
    return (reference - price) / reference


def decide(rule: Rule, current: Status, reading: Reading) -> Decision:
    """Apply one reading. Returns the state to persist and what to write.

    The order of the three phases is load-bearing. The trading day rolls first
    because the daily notification cap is meaningless against a stale day.
    Availability is checked second, because an unusable reading must freeze the
    machine before any threshold is compared -- comparing first and freezing
    afterwards is how a fallback price sneaks into a decision.
    """
    status = current

    # -- 1. trading day rollover ----------------------------------------------
    if reading.trading_day != status.trading_day:
        status = replace(status, trading_day=reading.trading_day, fire_count_today=0)
        if current.state is State.RESOLVED:
            # The only exit from RESOLVED. Evaluation resumes next cycle from
            # OK; doing it in the same call would let one reading cross two
            # transitions and produce an event log that cannot be replayed
            # one step at a time.
            return Decision(
                status=replace(
                    status,
                    state=State.OK,
                    condition_met_since=None,
                    last_notified_metric=None,
                ),
                from_state=State.RESOLVED,
                notify=False,
                reason=f"trading day rolled to {reading.trading_day.isoformat()}",
            )

    # -- 2. availability ------------------------------------------------------
    if reading.severity is None:
        if status.state is State.INSUFFICIENT_DATA:
            return Decision(status, None, False, "still no usable data")
        return Decision(
            status=replace(
                status,
                state=State.INSUFFICIENT_DATA,
                state_before_insufficient=status.state,
            ),
            from_state=status.state,
            notify=False,
            reason=reading.unavailable_reason or "no usable data",
        )

    if status.state is State.INSUFFICIENT_DATA:
        # condition_met_since is deliberately carried through untouched. See
        # the module docstring for the gap that leaves open.
        restored = status.state_before_insufficient or State.OK
        return Decision(
            status=replace(status, state=restored, state_before_insufficient=None),
            from_state=State.INSUFFICIENT_DATA,
            notify=False,
            reason=f"data recovered, returning to {restored.value}",
        )

    # -- 3. the threshold -----------------------------------------------------
    met = reading.severity >= rule.threshold
    # Recovery is not "no longer met". It has to clear the hysteresis band, or
    # a value sitting on the threshold alternates FIRING and RESOLVED forever
    # and sends a mail every time the cooldown expires.
    recovered = reading.severity <= rule.threshold - rule.hysteresis

    if status.state is State.OK:
        if met:
            return Decision(
                replace(status, state=State.PENDING, condition_met_since=reading.at),
                State.OK,
                False,
                "condition met, sustain window started",
            )
        return Decision(status, None, False, "condition not met")

    if status.state is State.PENDING:
        if not met:
            return Decision(
                replace(status, state=State.OK, condition_met_since=None),
                State.PENDING,
                False,
                "condition no longer met before the sustain window elapsed",
            )
        since = status.condition_met_since or reading.at
        if reading.at - since < timedelta(seconds=rule.sustain_seconds):
            return Decision(status, None, False, "sustain window has not elapsed")
        return _fire(rule, status, reading)

    if status.state is State.FIRING:
        if recovered:
            return Decision(
                replace(status, state=State.RESOLVED, condition_met_since=None),
                State.FIRING,
                False,
                "recovered past the hysteresis band",
            )
        return _renotify(rule, status, reading)

    if status.state is State.ACKED:
        if recovered:
            return Decision(
                replace(status, state=State.RESOLVED, condition_met_since=None),
                State.ACKED,
                False,
                "recovered past the hysteresis band",
            )
        # An acknowledgement is the user saying "I know". Renotification while
        # ACKED would make the button useless.
        return Decision(status, None, False, "acknowledged, notifications suppressed")

    # RESOLVED. The transition table gives it exactly one exit, handled in
    # phase 1: the trading day rolling over. A second episode on the same day
    # is reachable through FIRING -> FIRING after the cooldown, which is what
    # max_per_trading_day counts; it is not a second OK -> PENDING -> FIRING
    # cycle. Adding RESOLVED -> PENDING would put two independent controls on
    # the same behaviour and they would eventually disagree.
    return Decision(status, None, False, "resolved for this trading day")


def _fire(rule: Rule, status: Status, reading: Reading) -> Decision:
    """PENDING -> FIRING. The transition always happens; the mail may not."""
    allowed = status.fire_count_today < rule.max_per_trading_day
    return Decision(
        status=replace(
            status,
            state=State.FIRING,
            fire_count_today=status.fire_count_today + (1 if allowed else 0),
            last_fired_at=reading.at if allowed else status.last_fired_at,
            last_notified_metric=(reading.severity if allowed else status.last_notified_metric),
        ),
        from_state=State.PENDING,
        notify=allowed,
        reason=(
            "sustain window elapsed"
            if allowed
            else "sustain window elapsed, but the daily notification cap is reached"
        ),
    )


def _renotify(rule: Rule, status: Status, reading: Reading) -> Decision:
    """Still FIRING. Three independent gates, each of which alone is not enough.

    `cooldown_minutes` bounds how often; `max_per_trading_day` bounds how many;
    `renotify_on_worsening_by` bounds on what grounds. The third exists because
    the first two cannot express "this has been bad for three weeks, stop
    telling me daily unless it gets worse" -- a cooldown long enough to silence
    that would also silence a genuine second event.
    """
    if status.fire_count_today >= rule.max_per_trading_day:
        return Decision(status, None, False, "daily notification cap reached")

    if status.last_fired_at is not None and reading.at - status.last_fired_at < timedelta(
        minutes=rule.cooldown_minutes
    ):
        return Decision(status, None, False, "cooldown has not elapsed")

    if rule.renotify_on_worsening_by is not None:
        floor = (status.last_notified_metric or Decimal(0)) + rule.renotify_on_worsening_by
        if reading.severity is None or reading.severity < floor:
            return Decision(status, None, False, "not worse enough since the last notification")

    return Decision(
        status=replace(
            status,
            fire_count_today=status.fire_count_today + 1,
            last_fired_at=reading.at,
            last_notified_metric=reading.severity,
        ),
        from_state=State.FIRING,
        notify=True,
        reason="still firing after the cooldown",
    )


# ---------------------------------------------------------------------------
# What this codebase can evaluate, as a closed set a reader can be shown
# ---------------------------------------------------------------------------
#
# `services/alerts._read` has always decided this, in three `return None`
# branches whose docstring already argues the decision is pure: "Every such
# check happens first, before a single read. Capability does not depend on
# data." It was right and the code was in the wrong place -- a verdict living
# inside an impure function is a verdict no page can render and no pure test can
# reach, which is the shape this project has now paid for four times.
#
# It matters here because `/alerts` has to distinguish three refusals that a
# state chip alone collapses into one, and they are **three different fixes**:
#
#   * `no_type_evaluator`       nobody has written an evaluator for this rule
#                               type. `vol_normalized_drop` needs `risk_model`;
#                               `metric_threshold` needs `portfolio_metric`;
#                               `limit_proximity` needs an A-share spot feed.
#   * `no_reference_evaluator`  the type is evaluated, this *reference* is not.
#                               `trailing_high_n` is the only one left, and its
#                               stated blocker -- N days of bars -- has expired:
#                               `daily_bar` reaches back to 2023 in two adjustment
#                               series. What remains is code.
#   * `no_metric_evaluator`     the portfolio-scoped type is evaluated, this
#                               *metric* is not. `beta_vs_benchmark` and
#                               `benchmark_sigma_percentile` are the live cases:
#                               `risk_model` implements neither, and both of its
#                               refusals are unconditional literals. The series
#                               they would read exists since Unit 34, which gave
#                               `SPY` an `alpaca` alias and three years of both
#                               adjustments -- so this is a day's work and no
#                               longer a day's wait. It is the reference verdict's
#                               sibling and not the same token, because the two
#                               name different fields of the rule -- one `ref`,
#                               one `metric` -- and an operator reading the skip
#                               line has to know which one to change.
#   * `reference_needs_clock`   `market_clock` has no calendar for this venue.
#                               XSHE is the live case -- it keys both staleness
#                               threshold tables and `exchange_calendars` has no
#                               such calendar -- and no amount of data fixes it.
#   * `no_calendar_for_day`     there is a calendar and it does not reach this
#                               date. `scripts/capture_exchange_calendar.py` has
#                               to be re-run and its output committed.
#
# Sending somebody to collect data for the third, or to check a feed for the
# first, is the same class of mistake as `1H` and `1D` sharing one sentence. The
# fourth and fifth are two fixes and not one: add a venue to the capture, or
# re-run a capture that has reached its horizon.
#
# The verdict is per **(rule, instrument)** and not per rule: one rule is
# evaluated on BTCUSDT and refused on an uncovered venue in the same breath. A
# per-rule answer would have to pick one of them.
#
# `reference_needs_clock` kept its name when `market_clock` landed and its
# meaning changed from "this exchange has sessions" to "this exchange has no
# calendar". The name now reads as being about the reference and is about the
# venue, which is a real wart. Kept because the rendered copy ("Needs a trading
# calendar") is accurate under both meanings and points at the same fix, and
# renaming a token costs a coordinated change across the wire, both message
# catalogues and three documents that describe history, for no behaviour.
EVALUATED = "evaluated"
NO_TYPE_EVALUATOR = "no_type_evaluator"
NO_REFERENCE_EVALUATOR = "no_reference_evaluator"
NO_METRIC_EVALUATOR = "no_metric_evaluator"
REFERENCE_NEEDS_CLOCK = "reference_needs_clock"
NO_CALENDAR_FOR_DAY = "no_calendar_for_day"
CAPABILITIES = (
    EVALUATED,
    NO_TYPE_EVALUATOR,
    NO_REFERENCE_EVALUATOR,
    NO_METRIC_EVALUATOR,
    REFERENCE_NEEDS_CLOCK,
    NO_CALENDAR_FOR_DAY,
)

# The instrument a rule is about has been switched off, so nothing is fetching a
# price for it and nothing ever will until somebody switches it back on.
#
# **Not a seventh member of `CAPABILITIES`, and the distinction is the reason this
# constant exists separately.** Capability is a decision table over what the
# codebase has written: it cannot move without a deploy, which is precisely what
# lets a caller read it before it reads anything else. `is_active` is a column.
# Putting this in that tuple would make a rule come back `unsupported` or not
# depending on the contents of a table, which is the failure `docs/LESSONS.md`
# records this codebase getting wrong once, when a verdict depended on whether a
# price happened to be in Redis.
#
# So it is a verdict `evaluability` can return and `capability` cannot, and the
# closed set the two share is this one rather than `CAPABILITIES`.
INSTRUMENT_INACTIVE = "instrument_inactive"

# Everything `evaluability` may answer: the six code verdicts plus the one that is
# about data. Every consumer that must handle all of them -- the skip messages, the
# page's copy -- reads this and not `CAPABILITIES`.
EVALUABILITY_VERDICTS = (*CAPABILITIES, INSTRUMENT_INACTIVE)

# `market_clock` coverage tokens, mapped onto this vocabulary. A dict rather than
# a chain of ifs so a coverage token added upstream and forgotten here is a
# KeyError a test catches, not a branch that silently falls through to
# `EVALUATED` -- which would report a venue nobody can answer for as evaluable.
CALENDAR_VERDICTS = {
    market_clock.NO_CALENDAR_FOR_EXCHANGE: REFERENCE_NEEDS_CLOCK,
    market_clock.BEFORE_VALID_FROM: NO_CALENDAR_FOR_DAY,
    market_clock.BEYOND_VALID_THROUGH: NO_CALENDAR_FOR_DAY,
}

# The one rule type with an evaluator, and the references it can actually read.
# Deliberately not `store.alerts.MINUTE_RULE_TYPES`, which is a different
# question with a different answer: that tuple says which rules the minute job
# **selects**, and it contains `vol_normalized_drop`, which is selected and then
# skipped. Deriving the page's verdict from it would report a rule as evaluated
# that the worker declines every minute.
EVALUATED_RULE_TYPES = ("drawdown_from_ref", "metric_threshold")
EVALUATED_REFERENCES = ("prev_close", "day_open", "cost_basis")
# `cost_basis` is the one reference whose answer depends on **which account** the rule
# is about, which is why the account dimension and this reference landed together: with
# only the first two, a rule fires at the same instant under every account.

# The metrics a `metric_threshold` rule can actually be about. Six of
# `risk_model.PORTFOLIO_METRICS`' eight, and the two that are missing are missing
# for a reason no amount of data changes: `beta_vs_benchmark` and
# `benchmark_sigma_percentile` need a comparison nothing has written, so
# `risk_model` returns `no_benchmark` for them from an unconditional literal. The
# *series* stopped being the blocker in Unit 34, which aliased `SPY` to `alpaca`
# and backfilled three years of both adjustments -- what is left is code.
#
# Listed here rather than derived from `PORTFOLIO_METRICS` on purpose. That tuple
# is the *storage* value set -- every member gets a `portfolio_metric` row, two of
# them always carrying a reason instead of a value -- and this is the set an
# evaluator can read a number out of. Deriving one from the other would make a
# metric evaluable the moment somebody added it to the table's vocabulary, which
# is the drift `capability` exists to refuse: a verdict must move only when code
# moves.
EVALUATED_METRICS = (
    "avg_pairwise_corr",
    "es95_1d",
    "hhi",
    "portfolio_sigma_ann",
    "top1_weight",
    "var95_1d",
)

# `SESSION_SENSITIVE_REFERENCES` used to live here, naming `day_open` as the one
# reference that could only be read where the day had no session structure. It is
# gone rather than emptied: with a calendar, `day_open` reads the session open on
# any covered venue, and `prev_close` needs the trading *day*, which is equally
# unanswerable without one. Calendar coverage therefore gates every reference
# rather than a subset, and there is no distinction left for the constant to
# carry.

# Rule types that are about the portfolio rather than about one holding, so they
# keep exactly one `alert_state` row with a NULL instrument rather than fanning
# out over the T1 watchlist.
#
# Here rather than in the SQL that fans out, and rather than in a `CASE` inside
# it, because the alternative is ten identical rows on a page for a rule that is
# evaluated once -- a fan-out is a decision about what a rule *means*, and this
# project has been bitten four times by a decision that lived where no pure test
# could reach it.
PORTFOLIO_SCOPED_TYPES = ("metric_threshold",)


def fans_out_over_instruments(rule_type: str | None) -> bool:
    """Whether this rule is evaluated once per T1 instrument.

    An unknown type fans out, which is the safe direction: an unrecognised rule
    shown once per holding is noisy, and shown once with no symbol it would claim
    to be portfolio-wide -- asserting a scope nobody wrote. Over-showing beats
    mislabelling, the same reasoning as `MARKET_SOURCES` being an allowlist.
    """
    return rule_type not in PORTFOLIO_SCOPED_TYPES


# The comparators a `metric_threshold` rule may be written with, and the two
# directions they collapse onto. `schemas/alert_rule.v1.json` admits four; the
# engine has one comparison and it is inclusive (`severity >= threshold`), so the
# strict and non-strict forms of each direction are not distinguished.
#
# That collapse is stated rather than hidden because it is a real, if tiny, change
# of meaning: a `gt` rule fires when the metric is exactly equal to its threshold,
# where a literal reading would not. It is the over-warning direction, which is the
# side this codebase takes everywhere it has the choice -- `fans_out_over_instruments`
# defaulting an unknown type to fanning out, `MARKET_SOURCES` being an allowlist. On
# a figure quantized to eight places, exact equality is also close to unreachable.
#
# The alternative was threading a strictness flag through `decide`, which would put
# a second comparison in the state machine to serve a distinction nobody has asked
# for. If somebody does, this is the comment to delete.
GT = "gt"
GTE = "gte"
LT = "lt"
LTE = "lte"
COMPARATORS = (GT, GTE, LT, LTE)
_RISING = (GT, GTE)
_FALLING = (LT, LTE)


def is_falling(comparator: str) -> bool:
    """Whether this comparator fires as the metric goes **down**.

    Exposed so a caller can validate a comparator before it has a value to
    normalise. `evaluate_trend` needs that: an unreadable rule must be skipped with
    the other unusable ones rather than raising in the middle of the loop, where it
    would take every remaining rule's evaluation down with it.
    """
    if comparator in _RISING:
        return False
    if comparator in _FALLING:
        return True
    raise InvalidRuleError(f"comparator must be one of {COMPARATORS}: {comparator!r}")


def normalise_metric(
    value: Decimal, threshold: Decimal, comparator: str
) -> tuple[Decimal, Decimal]:
    """One (severity, threshold) pair in the engine's own direction.

    The engine only ever asks `severity >= threshold` and requires that larger is
    worse; the normalisation happens in the caller. This is that normalisation,
    written once here rather than inline in the job handler that needs it, because
    a sign convention living inside an I/O function is a sign convention no pure
    test can reach -- and getting it wrong is silent: the rule simply never fires,
    or fires always.

    Three rules, and only two of the three quantities move:

      * `gt` and `gte` are already the engine's direction. Nothing changes.
      * `lt` and `lte` negate **both** value and threshold. `corr < 0.30` becomes
        `-corr >= -0.30`, which is the same claim.
      * hysteresis is **not** passed here and must not be negated. It is a margin
        -- a width, not a position -- so it stays positive under both comparators.
        `hysteresis_abs` is named for being absolute, and Block 07 chose an
        absolute band over a percentage precisely because these metrics are not
        all ratios.

    The negated value is what `alert_state.last_notified_metric` and
    `alert_event.observed_metric` store, which is stated in the module docstring
    and worth repeating here: a stored value and a threshold are always directly
    comparable, at the cost of an `lt` rule's history reading as negative.
    """
    if is_falling(comparator):
        return -value, -threshold
    return value, threshold


def capability(rule_type: str | None, reference: str | None, metric: str | None = None) -> str:
    """Whether the code can evaluate this rule at all, and if not, why.

    **Only what the codebase has written.** No calendar, no prices, no date --
    nothing here can change without a code change, which is what lets a caller
    read this before it reads anything else. Calendar coverage is a separate
    question with its own function below, and `evaluability` composes the two in
    the order that keeps their sentences straight.

    The order of the two tests is load-bearing, the same way `fold_effect`'s
    reversal test has to come first: type before reference, because
    `vol_normalized_drop` carries no `ref` at all and asking about one would
    report a missing reference for a rule whose reference is not the problem.

    `exchange_is_continuous` is a bool rather than an exchange name because that
    question belongs to `market_clock`, which now owns it: the caller asks
    `market_clock.is_continuous` and passes the answer. It stayed a bool when
    that module landed rather than becoming an import, and the reason is worth
    keeping -- this function is a decision table over what the codebase has
    written, and a calendar lookup inside it would make the verdict depend on
    captured data as well as on code. Capability must not move when the data
    does; that is the whole distinction `docs/LESSONS.md` records this codebase
    getting wrong once, when a rule came back `unsupported` or
    `INSUFFICIENT_DATA` depending on whether a price happened to be in Redis.
    """
    if rule_type not in EVALUATED_RULE_TYPES:
        return NO_TYPE_EVALUATOR
    if not fans_out_over_instruments(rule_type):
        # A portfolio-scoped rule is about a metric, and asking it about a
        # reference would report a missing reference for a rule that has none --
        # the identical mistake the type-before-reference ordering above exists to
        # avoid, one branch further in. `metric` defaults to None, so a caller
        # that forgets to pass one gets a refusal rather than a pass; that is the
        # safe direction, and the same reasoning as `fans_out_over_instruments`
        # defaulting an unknown type to fanning out.
        return EVALUATED if metric in EVALUATED_METRICS else NO_METRIC_EVALUATOR
    if reference not in EVALUATED_REFERENCES:
        return NO_REFERENCE_EVALUATOR
    return EVALUATED


def calendar_verdict(coverage: str) -> str:
    """One `market_clock.covers()` answer, in this module vocabulary."""
    if coverage == market_clock.COVERED:
        return EVALUATED
    return CALENDAR_VERDICTS[coverage]


def evaluability(
    rule_type: str | None,
    reference: str | None,
    calendar_coverage: str | None,
    metric: str | None = None,
    *,
    instrument_active: bool | None = None,
) -> str:
    """The whole verdict for one (rule, instrument), in one place.

    The worker and the page have to reach the same answer, and the ordering
    between the two questions is the part that would drift if each composed it
    itself. **Code capability is read first**: `cost_basis` is refused on every
    venue, so asking the calendar before the reference would blame a venue for a
    gap in our own code -- the same mistake, one layer up, that `docs/LESSONS.md`
    records when a rule came back `unsupported` or `INSUFFICIENT_DATA` depending
    on whether a price happened to be in Redis.

    ## `instrument_active` is asked after the code and before the calendar

    A deactivated instrument is not being polled and is not being streamed, so no
    price is coming and none will. Asking the calendar first would answer "needs a
    trading calendar" about an instrument nobody is fetching -- the same shape as
    blaming a venue for a gap in our own code, one step further in. And asking it
    before `capability` would blame the reader's switch for a rule this build
    cannot evaluate on any instrument.

    It is **not** part of `capability`, because `is_active` is a column and
    capability must not move when data does. See `INSTRUMENT_INACTIVE`.

    The rule is not dropped from the fan-out for this. A rule that silently never
    fires cannot be told from one that is being watched, which is the danger
    `test_an_unknown_metric_is_refused_rather_than_assumed` names and the reason the
    account dimension did not narrow the fan-out either. It is evaluated, refused,
    and the refusal has a sentence.

    ## `calendar_coverage` and `instrument_active` are both None exactly when the rule has no venue

    A portfolio spans exchanges, so a portfolio-scoped rule has no exchange to ask
    `market_clock.covers` about -- which is the same reason
    `services/portfolio.get_risk_metrics` dates its window with the
    venue-agnostic `settled_utc_day` rather than `last_settled_session`.

    So the calendar question is *skipped* for such a rule, and the caller says so
    by passing None. It is an assertion rather than a default because the
    alternative was live in this codebase: the page used to hand
    `NO_CALENDAR_FOR_EXCHANGE` in for a portfolio rule and note in a comment that
    it "can never decide anything today, since such a rule is refused on its type
    first". That was true only while `metric_threshold` had no evaluator, and the
    moment it got one the fallback would have started answering "needs a trading
    calendar" about a rule that needs no calendar at all. A fabricated coverage
    token is a marker for absent being compared as if it were a value, which is
    the hazard this project has paid for twice.
    """
    scoped_to_portfolio = not fans_out_over_instruments(rule_type)
    if scoped_to_portfolio != (calendar_coverage is None):
        raise InvalidRuleError(
            "calendar_coverage must be None for a portfolio-scoped rule and a "
            f"coverage token otherwise: rule_type={rule_type!r} "
            f"calendar_coverage={calendar_coverage!r}"
        )
    # Asserted rather than defaulted, for the reason the line above is: a
    # portfolio-scoped rule has no instrument, so `True` would be a fabricated
    # answer about a row that does not exist, and an instrument-scoped rule
    # silently defaulting to "active" would report a switched-off instrument as
    # evaluable -- an absent marker read as a value, twice.
    if scoped_to_portfolio != (instrument_active is None):
        raise InvalidRuleError(
            "instrument_active must be None for a portfolio-scoped rule and a "
            f"bool otherwise: rule_type={rule_type!r} "
            f"instrument_active={instrument_active!r}"
        )

    verdict = capability(rule_type, reference, metric)
    if verdict != EVALUATED:
        return verdict
    if instrument_active is False:
        return INSTRUMENT_INACTIVE
    if calendar_coverage is None:
        return EVALUATED
    return calendar_verdict(calendar_coverage)


# ---------------------------------------------------------------------------
# Acknowledgement: the one transition a person makes rather than a price
# ---------------------------------------------------------------------------
#
# `decide` cannot serve this. Its input is a `Reading`, and an acknowledgement is
# not a reading -- there is no price, no severity and no instant the market
# produced. But *which* states may be acknowledged is transition-table
# knowledge, and the transition table lives in this module, so the decision does
# too rather than becoming an `if` in a service.
#
# `ACKED` had no producer at all before this: `decide` reads that state and never
# writes it, so the branch suppressing renotification while acknowledged was
# unreachable in production.
ACKNOWLEDGED = "acknowledged"
ALREADY_ACKNOWLEDGED = "already_acknowledged"
NOT_FIRING = "not_firing"
ACK_OUTCOMES = (ACKNOWLEDGED, ALREADY_ACKNOWLEDGED, NOT_FIRING)


@dataclass(frozen=True, slots=True)
class Acknowledgement:
    """The shape of `Decision`, for the same reason: one write path, one shape.

    `from_state is None` means nothing is to be appended to `alert_event`, which
    is what makes acking twice indistinguishable from acking once. At-least-once
    is a project invariant and `alert_event` is append-only, so a second ack must
    not write a second row -- an audit log claiming two acknowledgements where a
    reader pressed a button twice is a log that has to be explained.
    """

    outcome: str
    status: Status
    from_state: State | None
    reason: str

    @property
    def transitioned(self) -> bool:
        return self.from_state is not None


def acknowledge(current: Status) -> Acknowledgement:
    """FIRING -> ACKED, idempotently, plus the one case that is not that.

    Three answers, and the third is a state the seeded development rule spends
    most of its life in. `INSUFFICIENT_DATA` is absorbing and carries the state
    it came from, so an alert that fired and then went blind is *displayed* as
    insufficient while `state_before_insufficient` still says FIRING -- and on
    recovery `decide` returns there and renotifies once the cooldown is past.
    Refusing the ack in that state would take the button away exactly when the
    reader has just been mailed about a real firing, and would then mail them
    again. So the acknowledgement is written to the **snapshot**, which is what
    that column is for, and the visible state is left alone because the data
    really is still missing.

    Everything else is `not_firing`, one answer rather than four, because the
    remedy is identical: there is nothing to acknowledge. The reason names the
    state, so the page never has to guess which of them it met.
    """
    if current.state is State.ACKED:
        return Acknowledgement(ALREADY_ACKNOWLEDGED, current, None, "already acknowledged")

    if current.state is State.FIRING:
        return Acknowledgement(
            ACKNOWLEDGED,
            replace(current, state=State.ACKED),
            State.FIRING,
            "acknowledged by the user",
        )

    if (
        current.state is State.INSUFFICIENT_DATA
        and current.state_before_insufficient is State.FIRING
    ):
        return Acknowledgement(
            ACKNOWLEDGED,
            replace(current, state_before_insufficient=State.ACKED),
            # from == to, which `_renotify` already establishes as legitimate:
            # the event records that something happened, not that the visible
            # state changed. Without the row there would be no audit trace of an
            # acknowledgement at all on this path.
            State.INSUFFICIENT_DATA,
            "acknowledged while data is unavailable; recovery will return to ACKED",
        )

    if current.state is State.INSUFFICIENT_DATA:
        return Acknowledgement(
            NOT_FIRING,
            current,
            None,
            "data is unavailable and the state before that was "
            f"{(current.state_before_insufficient or State.OK).value}, not FIRING",
        )

    return Acknowledgement(NOT_FIRING, current, None, f"state is {current.state.value}, not FIRING")
