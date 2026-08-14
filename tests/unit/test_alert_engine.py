"""domain.alert_engine -- the transition table, verified one edge at a time.

The table in Block 02 section 5 is the contract, so most of this file is one
test per listed edge. The three tests that are not edges are the ones worth
reading: cadence independence, hysteresis flapping, and the INSUFFICIENT_DATA
round trip. Each of those guards a property that no single transition can
express and that a plausible refactor would quietly break.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.alert_engine import (
    Decision,
    InvalidRuleError,
    Reading,
    Rule,
    State,
    Status,
    decide,
    drawdown_from,
)

T0 = datetime(2026, 8, 5, 14, 0, 0, tzinfo=UTC)
DAY = date(2026, 8, 5)
NEXT_DAY = date(2026, 8, 6)

# A 5% drawdown, held for two minutes, with a one-point recovery band.
RULE = Rule(
    threshold=Decimal("0.05"),
    hysteresis=Decimal("0.01"),
    sustain_seconds=120,
    cooldown_minutes=60,
    max_per_trading_day=1,
)


def status(state: State = State.OK, **kw) -> Status:
    return Status(trading_day=DAY, state=state, **kw)


def reading(offset_seconds: int, severity: str | None, *, day: date = DAY) -> Reading:
    return Reading(
        at=T0 + timedelta(seconds=offset_seconds),
        trading_day=day,
        severity=Decimal(severity) if severity is not None else None,
        unavailable_reason=None if severity is not None else "last price is stale",
    )


def edge(decision: Decision) -> tuple[State | None, State, bool]:
    return (decision.from_state, decision.status.state, decision.notify)


# -- the transition table -----------------------------------------------------


def test_ok_to_pending_starts_the_clock():
    got = decide(RULE, status(State.OK), reading(0, "0.06"))
    assert edge(got) == (State.OK, State.PENDING, False)
    assert got.status.condition_met_since == T0


def test_ok_stays_ok_below_the_threshold():
    got = decide(RULE, status(State.OK), reading(0, "0.04"))
    assert edge(got) == (None, State.OK, False)
    assert got.status.condition_met_since is None


def test_pending_to_firing_when_the_window_elapses():
    before = status(State.PENDING, condition_met_since=T0)
    got = decide(RULE, before, reading(120, "0.06"))
    assert edge(got) == (State.PENDING, State.FIRING, True)
    assert got.status.fire_count_today == 1
    assert got.status.last_notified_metric == Decimal("0.06")


def test_pending_holds_while_the_window_is_still_running():
    before = status(State.PENDING, condition_met_since=T0)
    got = decide(RULE, before, reading(119, "0.06"))
    assert edge(got) == (None, State.PENDING, False)
    assert got.status == before


def test_pending_back_to_ok_clears_the_clock():
    before = status(State.PENDING, condition_met_since=T0)
    got = decide(RULE, before, reading(60, "0.01"))
    assert edge(got) == (State.PENDING, State.OK, False)
    assert got.status.condition_met_since is None


def test_firing_to_resolved_on_recovery():
    before = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    got = decide(RULE, before, reading(300, "0.03"))
    assert edge(got) == (State.FIRING, State.RESOLVED, False)


def test_acked_to_resolved_on_recovery():
    before = status(State.ACKED, fire_count_today=1, last_fired_at=T0)
    got = decide(RULE, before, reading(300, "0.03"))
    assert edge(got) == (State.ACKED, State.RESOLVED, False)


def test_acked_never_renotifies():
    """The point of the ack button. If it kept mailing, nobody would press it."""
    lenient = Rule(
        threshold=Decimal("0.05"),
        hysteresis=Decimal("0.01"),
        sustain_seconds=0,
        cooldown_minutes=0,
        max_per_trading_day=10,
    )
    before = status(State.ACKED, fire_count_today=1, last_fired_at=T0)
    got = decide(lenient, before, reading(86_400, "0.30"))
    assert edge(got) == (None, State.ACKED, False)


def test_resolved_is_terminal_until_the_day_rolls():
    before = status(State.RESOLVED, fire_count_today=1, last_fired_at=T0)
    got = decide(RULE, before, reading(300, "0.20"))
    assert edge(got) == (None, State.RESOLVED, False)


def test_resolved_to_ok_when_the_trading_day_rolls():
    before = status(State.RESOLVED, fire_count_today=1, last_fired_at=T0)
    got = decide(RULE, before, reading(86_400, "0.00", day=NEXT_DAY))
    assert edge(got) == (State.RESOLVED, State.OK, False)
    assert got.status.trading_day == NEXT_DAY
    assert got.status.fire_count_today == 0


def test_the_daily_count_resets_without_a_transition():
    """A rollover from any other state is bookkeeping, not an event."""
    before = status(State.OK, fire_count_today=1)
    got = decide(RULE, before, reading(86_400, "0.00", day=NEXT_DAY))
    assert edge(got) == (None, State.OK, False)
    assert got.status.fire_count_today == 0
    assert got.status.trading_day == NEXT_DAY


# -- INSUFFICIENT_DATA --------------------------------------------------------


@pytest.mark.parametrize(
    "frm", [State.OK, State.PENDING, State.FIRING, State.ACKED, State.RESOLVED]
)
def test_any_state_freezes_when_the_reading_is_unusable(frm: State):
    got = decide(RULE, status(frm, condition_met_since=T0), reading(60, None))
    assert edge(got) == (frm, State.INSUFFICIENT_DATA, False)
    assert got.status.state_before_insufficient is frm
    assert got.reason == "last price is stale"


def test_insufficient_data_does_not_re_enter_itself():
    before = status(State.INSUFFICIENT_DATA, state_before_insufficient=State.PENDING)
    got = decide(RULE, before, reading(60, None))
    assert edge(got) == (None, State.INSUFFICIENT_DATA, False)
    assert got.status == before


def test_recovery_returns_to_the_snapshot_not_to_ok():
    """The whole reason the column exists. Resetting to OK would discard a
    PENDING timer every time a provider hiccups, and the sustain window would
    restart from zero on every blip."""
    before = status(
        State.INSUFFICIENT_DATA,
        state_before_insufficient=State.PENDING,
        condition_met_since=T0,
    )
    got = decide(RULE, before, reading(60, "0.06"))
    assert edge(got) == (State.INSUFFICIENT_DATA, State.PENDING, False)
    assert got.status.state_before_insufficient is None
    assert got.status.condition_met_since == T0


def test_the_sustain_timer_survives_an_outage():
    """Freeze, do not reset: the clock kept running, the machine did not."""
    frozen = status(
        State.INSUFFICIENT_DATA,
        state_before_insufficient=State.PENDING,
        condition_met_since=T0,
    )
    restored = decide(RULE, frozen, reading(200, "0.06")).status
    fired = decide(RULE, restored, reading(230, "0.06"))
    assert edge(fired) == (State.PENDING, State.FIRING, True)


def test_a_frozen_machine_never_notifies():
    """No mail is sent off a reading we could not compute, from any state."""
    for frm in State:
        got = decide(RULE, status(frm, condition_met_since=T0), reading(60, None))
        assert got.notify is False


# -- properties, not edges ----------------------------------------------------


def _replay(step_seconds: int) -> list[tuple[State | None, State, bool]]:
    """Drive one price history at a fixed cadence, keeping only the transitions."""
    current = status(State.OK)
    edges: list[tuple[State | None, State, bool]] = []
    for second in range(0, 601, step_seconds):
        # 100 -> 94 (a 6% drawdown) -> 100. Held well past the sustain window.
        severity = "0.06" if 60 <= second <= 300 else "0.00"
        got = decide(RULE, current, reading(second, severity))
        if got.transitioned or got.notify:
            edges.append(edge(got))
        current = got.status
    return edges


def test_the_evaluation_cadence_is_a_performance_dial_only():
    """ARCHITECTURE.md: changing the rhythm must not change behaviour. If this
    test goes red, the machine has grown a counter somewhere -- the timestamp
    comparison is the only thing that makes 30s, 60s and 120s agree."""
    expected = [
        (State.OK, State.PENDING, False),
        (State.PENDING, State.FIRING, True),
        (State.FIRING, State.RESOLVED, False),
    ]
    assert _replay(30) == expected
    assert _replay(60) == expected
    assert _replay(120) == expected


def test_a_value_sitting_on_the_threshold_does_not_flap():
    """Without the hysteresis band this oscillation sends one mail per cooldown
    forever. `recovered` is deliberately not `not met`."""
    current = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    for step, severity in enumerate(["0.0501", "0.0499", "0.0500", "0.0498"], start=1):
        got = decide(RULE, current, reading(step * 3600, severity))
        assert got.transitioned is False, severity
        assert got.notify is False, severity
        current = got.status
    assert current.state is State.FIRING


def test_clearing_the_band_does_resolve():
    """The other half of the previous test: the band is a threshold, not a lock."""
    before = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    got = decide(RULE, before, reading(3600, "0.0400"))
    assert edge(got) == (State.FIRING, State.RESOLVED, False)


# -- notification gates -------------------------------------------------------


def test_the_daily_cap_suppresses_the_mail_but_not_the_transition():
    """alert_state must describe the price, not the mail policy. Blocking the
    transition to keep the inbox quiet would make the UI show OK during a
    drawdown."""
    before = status(State.PENDING, condition_met_since=T0, fire_count_today=1)
    got = decide(RULE, before, reading(120, "0.06"))
    assert edge(got) == (State.PENDING, State.FIRING, False)
    assert got.status.fire_count_today == 1


def test_a_second_notification_waits_for_the_cooldown():
    twice = Rule(
        threshold=Decimal("0.05"),
        hysteresis=Decimal("0.01"),
        sustain_seconds=120,
        cooldown_minutes=60,
        max_per_trading_day=2,
    )
    before = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    assert decide(twice, before, reading(3599, "0.06")).notify is False
    assert decide(twice, before, reading(3600, "0.06")).notify is True


def test_a_second_notification_is_an_event_too():
    """FIRING -> FIRING is in the table. Without the event row, the second mail
    has nothing in alert_event to explain it."""
    twice = Rule(
        threshold=Decimal("0.05"),
        hysteresis=Decimal("0.01"),
        sustain_seconds=120,
        cooldown_minutes=60,
        max_per_trading_day=2,
    )
    before = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    got = decide(twice, before, reading(3600, "0.07"))
    assert edge(got) == (State.FIRING, State.FIRING, True)
    assert got.status.last_notified_metric == Decimal("0.07")


def test_renotify_needs_the_value_to_have_worsened():
    """Cross-week noise: a drawdown that lasts three weeks should not mail daily."""
    trend = Rule(
        threshold=Decimal("0.05"),
        hysteresis=Decimal("0.01"),
        sustain_seconds=0,
        cooldown_minutes=1440,
        max_per_trading_day=5,
        renotify_on_worsening_by=Decimal("0.10"),
    )
    before = status(
        State.FIRING,
        fire_count_today=1,
        last_fired_at=T0,
        last_notified_metric=Decimal("0.12"),
    )
    assert decide(trend, before, reading(200_000, "0.19")).notify is False
    assert decide(trend, before, reading(200_000, "0.22")).notify is True


def test_the_cap_beats_the_cooldown():
    """Three gates, and any one of them alone is enough to stay silent."""
    before = status(State.FIRING, fire_count_today=1, last_fired_at=T0)
    assert decide(RULE, before, reading(86_400, "0.99")).notify is False


# -- severity -----------------------------------------------------------------


def test_drawdown_is_positive_below_the_reference():
    assert drawdown_from(Decimal("100"), Decimal("94")) == Decimal("0.06")


def test_drawdown_is_negative_above_the_reference():
    """Not clamped to zero. The hysteresis band lives just above the reference,
    and clamping would make every recovered price the same number."""
    assert drawdown_from(Decimal("100"), Decimal("110")) == Decimal("-0.1")


def test_drawdown_keeps_full_precision():
    """Exact where it can be, and not rounded where it cannot.

    58187.595 is exactly 5% below, so the ratio is exact. Half a cent away from
    it is not 5%, and the engine compares it against the threshold as it is --
    rounding to two places here would make a near miss fire.
    """
    assert drawdown_from(Decimal("61250.10"), Decimal("58187.595")) == Decimal("0.05")
    assert drawdown_from(Decimal("61250.10"), Decimal("58187.60")) < Decimal("0.05")


@pytest.mark.parametrize("bad", ["0", "-1", "NaN", "Infinity"])
def test_a_reference_that_cannot_be_divided_by_is_rejected(bad: str):
    with pytest.raises(InvalidRuleError):
        drawdown_from(Decimal(bad), Decimal("94"))


@pytest.mark.parametrize("bad", ["0", "-1", "NaN"])
def test_an_impossible_price_is_rejected(bad: str):
    with pytest.raises(InvalidRuleError):
        drawdown_from(Decimal("100"), Decimal(bad))


# -- rule validation ----------------------------------------------------------


@pytest.mark.parametrize("bad", ["0", "-0.01"])
def test_a_rule_without_hysteresis_is_refused(bad: str):
    """Enforced at evaluation as well as in the JSON Schema: a row written
    before the schema tightened still reaches the engine."""
    with pytest.raises(InvalidRuleError):
        Rule(
            threshold=Decimal("0.05"),
            hysteresis=Decimal(bad),
            sustain_seconds=60,
            cooldown_minutes=60,
            max_per_trading_day=1,
        )


def test_a_rule_that_can_never_notify_is_refused():
    with pytest.raises(InvalidRuleError):
        Rule(
            threshold=Decimal("0.05"),
            hysteresis=Decimal("0.01"),
            sustain_seconds=60,
            cooldown_minutes=60,
            max_per_trading_day=0,
        )


def test_a_naive_reading_timestamp_is_refused():
    with pytest.raises(InvalidRuleError):
        Reading(at=datetime(2026, 8, 5), trading_day=DAY, severity=Decimal("0.01"))
