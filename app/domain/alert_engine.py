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
            last_notified_metric=(
                reading.severity if allowed else status.last_notified_metric
            ),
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
