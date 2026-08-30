"""Trend alerts: the sign convention, the metric units, and the daily cadence.

Three separate claims, and only the first is obviously worth a test.

The **sign convention** is the one that fails silently. The engine has one
comparison and requires that larger is worse, so an `lt` rule is normalised by
negating both sides. Get it wrong and the rule never fires, or fires always;
either way nothing raises and nothing logs, and the only symptom is an alert that
does not arrive -- which is indistinguishable from a market that never moved.

The **metric units** matter because the mail is the artefact a person keeps. `hhi`
is an index and `top1_weight` is a share, so one of them reads as 0.19 and the
other as 31%; a single format string is right for one and wrong for the other, and
"wrong" here means a number that looks plausible.

The **daily cadence** is the claim Block 07 section 1.4 makes about the FSM: keying
on `condition_met_since` rather than on a counter means one state machine serves
both rhythms, so "sustained three days" is `sustain_seconds: 259200` and needs no
new code. That claim has never been exercised at a daily rhythm -- every existing
test steps the clock in minutes -- and an untested claim about rhythm-independence
is exactly the kind that turns out to hold only at the rhythm somebody tried.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.alert_engine import (
    COMPARATORS,
    EVALUATED_METRICS,
    GT,
    GTE,
    LT,
    LTE,
    InvalidRuleError,
    Reading,
    Rule,
    State,
    Status,
    decide,
    is_falling,
    normalise_metric,
)
from app.domain.alert_rules import METRIC_IS_PERCENT
from app.services.alerts import (
    _METRIC_LABEL,
    _metric_mail_payload,
    _render_metric,
    dedup_key,
)
from app.store.alerts import PortfolioRuleTarget
from app.store.portfolio_metric import StoredMetric

DAY = date(2026, 8, 18)


def d(value: str) -> Decimal:
    return Decimal(value)


# -- the sign convention -----------------------------------------------------


def test_a_rising_comparator_is_already_the_engines_direction():
    assert normalise_metric(d("0.31"), d("0.20"), GT) == (d("0.31"), d("0.20"))
    assert normalise_metric(d("0.31"), d("0.20"), GTE) == (d("0.31"), d("0.20"))


def test_a_falling_comparator_negates_both_sides_and_preserves_the_verdict():
    """The property, rather than the arithmetic: the claim must not change.

    `corr < 0.30` and `-corr >= -0.30` are the same statement, so for every value
    either side of the threshold the normalised comparison has to reach the answer
    the written rule asks for. Asserting the negation itself would pass just as
    happily if both signs were flipped in the wrong place.
    """
    threshold = d("0.30")
    for raw in ("0.10", "0.29", "0.30", "0.31", "0.90"):
        value = d(raw)
        severity, normalised = normalise_metric(value, threshold, LT)
        # What the engine will conclude, and what the rule actually said.
        assert (severity >= normalised) == (value <= threshold)


def test_hysteresis_is_a_width_and_is_never_negated():
    """It is not passed to `normalise_metric` at all, and that is the design.

    A band is a distance, not a position, so it stays positive under both
    directions -- which is also why Block 07 section 1.3 chose `hysteresis_abs`
    over a percentage: these metrics are not all ratios of the same thing.

    Asserted through `decide`, because the interesting failure is not the sign of a
    number but the recovery threshold landing on the wrong side of the firing one.
    A negated band would make the recovery test *easier* than the firing test, so a
    rule would resolve in the same evaluation that fired it.
    """
    value, threshold = normalise_metric(d("0.10"), d("0.30"), LT)
    rule = Rule(
        threshold=threshold,
        hysteresis=d("0.05"),
        sustain_seconds=0,
        cooldown_minutes=0,
        max_per_trading_day=1,
    )
    fired = fire(rule, Status(trading_day=DAY), value)
    assert fired.state is State.FIRING
    # Recovery has to be *past* the band, so the same reading must not resolve it.
    recovered = decide(
        rule,
        fired,
        Reading(at=datetime(2026, 8, 18, 5, tzinfo=UTC), trading_day=DAY, severity=value),
    )
    assert recovered.status.state is State.FIRING


@pytest.mark.parametrize("comparator", COMPARATORS)
def test_every_schema_comparator_is_handled(comparator: str):
    """`schemas/alert_rule.v1.json` admits four, so four must not raise.

    The schema and the code are two lists that have to agree, and the failure mode
    when they do not is not a rejected rule -- it is `normalise_metric` raising in
    the middle of the evaluation loop and taking every remaining rule down with it.
    """
    assert normalise_metric(d("1"), d("0"), comparator) in {(d("1"), d("0")), (d("-1"), d("0"))}
    assert isinstance(is_falling(comparator), bool)


def test_an_unknown_comparator_is_refused_rather_than_assumed():
    for bogus in ("eq", "approximately", "", "GT"):
        with pytest.raises(InvalidRuleError):
            is_falling(bogus)


def test_the_two_directions_do_not_overlap():
    """A comparator is rising or falling, never both and never neither."""
    assert {is_falling(c) for c in COMPARATORS} == {True, False}
    assert is_falling(LT) and is_falling(LTE)
    assert not is_falling(GT) and not is_falling(GTE)


# -- the metric units --------------------------------------------------------


def test_every_evaluable_metric_can_be_rendered():
    """The import-time assertion, restated where a reader will look for it.

    The lookup happens while building a mail -- after the event row is written and
    after the state has moved -- so a missing entry would fail the notification of
    an alert that had already fired. That is the most expensive place in the chain
    for a KeyError.
    """
    assert set(_METRIC_LABEL) == set(EVALUATED_METRICS)
    # The other half of a rendering lives in `domain/` now, because the create form
    # types a threshold in the unit this prints it in. Both halves are asserted here
    # so a metric added with a label and no unit still fails in one place.
    assert set(METRIC_IS_PERCENT) == set(EVALUATED_METRICS)
    for metric in EVALUATED_METRICS:
        assert _render_metric(d("0.1900"), metric)


def test_a_share_reads_as_a_percentage_and_an_index_does_not():
    """The asymmetry that a single format string gets wrong.

    0.19 of the portfolio in one holding is 19%. A Herfindahl index of 0.19 is
    0.19 -- rendering it as 19% is a category error, and one that produces a
    number nobody can reconcile with any other source.
    """
    assert _render_metric(d("0.19"), "top1_weight") == "19.00%"
    assert _render_metric(d("0.19"), "hhi") == "0.1900"
    assert _render_metric(d("0.41"), "avg_pairwise_corr") == "0.4100"
    assert _render_metric(d("0.22"), "portfolio_sigma_ann") == "22.00%"


def fire(rule: Rule, status: Status, severity: Decimal, day: date = DAY) -> Status:
    """Drive one alert from OK to FIRING and hand back the state.

    **Two readings, always, whatever `sustain_seconds` says.** `OK -> PENDING`
    starts the sustain window and `PENDING -> FIRING` is a separate transition, so
    even a zero-length window needs a second evaluation to cross. At a minute
    rhythm that is invisible; at a daily one it means a rule with no sustain
    requirement still fires on its *second* day, which is a thing to know before
    reading a demo that has not mailed yet as broken.
    """
    at = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
    for step in range(2):
        status = decide(
            rule,
            status,
            Reading(at=at + timedelta(hours=step), trading_day=day, severity=severity),
        ).status
    return status


def test_reaching_firing_takes_two_evaluations_even_with_no_sustain_window():
    """The property `fire` above relies on, asserted rather than assumed.

    Migration 016 chose `sustain_seconds = 60` so the acceptance run would read as
    three minute evaluations; the same shape holds here with a zero window, and it
    is why the trend acceptance drives the evaluation twice rather than once.
    """
    rule = sustained_rule(sustain_seconds=0)
    first = decide(rule, Status(trading_day=DAY), daily(0))
    assert first.status.state is State.PENDING
    assert first.notify is False

    second = decide(rule, first.status, daily(0, second=1))
    assert second.status.state is State.FIRING
    assert second.notify is True


def _fired(state: State = State.FIRING):
    class _Decision:
        status = Status(trading_day=DAY, state=state, fire_count_today=1)
        reason = "sustain window elapsed"

    return _Decision()


def test_the_mail_prints_the_number_the_rule_was_written_with():
    """The un-normalised value, and this is the whole reason the pair is passed.

    The state machine stores the normalised figure so a stored value and a
    threshold stay directly comparable. A reader needs the other one: telling
    somebody their correlation is -0.30 because the rule used `lt` is a number that
    contradicts every other place they can see it.
    """
    payload = _metric_mail_payload(
        PortfolioRuleTarget(
            alert_rule_id=1,
            user_id=1,
            user_email="demo@example.com",
            rule_key="conc",
            version=1,
            spec_json="{}",
        ),
        _fired(),
        metric="avg_pairwise_corr",
        comparator=LT,
        observed=d("0.28"),
        threshold=d("0.30"),
        sustain_seconds=259200,
        at=datetime(2026, 8, 18, 9, 30, tzinfo=UTC),
    )
    assert "0.2800" in payload["rendered"]
    assert "-0.2800" not in payload["rendered"]
    assert "below" in payload["subject"]
    # No symbol anywhere: there is no instrument, and a placeholder would be a
    # claim about one.
    assert "symbol" not in payload
    # One label per fact. `Observed` was on both the value and the timestamp, so a
    # percentage and an instant read as the same field.
    assert payload["rendered"].count("Observed") == 1
    assert "As of" in payload["rendered"]
    assert "Sustained 3 day(s) required" in payload["rendered"]


def test_a_rule_with_no_sustain_window_says_nothing_about_one():
    """The line is omitted rather than rendered as zero.

    `sustain_seconds // 86400` printed "0 day(s) required" for the seeded demo
    rule, which genuinely has no window -- and identically for a one-hour window,
    which has one. Two different facts sharing a sentence, in the artefact a person
    keeps.
    """
    target = PortfolioRuleTarget(
        alert_rule_id=1,
        user_id=1,
        user_email="demo@example.com",
        rule_key="conc",
        version=1,
        spec_json="{}",
    )
    common = dict(
        metric="top1_weight",
        comparator=GT,
        observed=d("0.31"),
        threshold=d("0.20"),
        at=datetime(2026, 8, 18, tzinfo=UTC),
    )
    none = _metric_mail_payload(target, _fired(), sustain_seconds=0, **common)
    assert "Sustained" not in none["rendered"]

    hour = _metric_mail_payload(target, _fired(), sustain_seconds=3600, **common)
    assert "1 hour(s) required" in hour["rendered"]
    assert "0 day" not in hour["rendered"]


def test_the_mail_names_the_direction_the_rule_was_written_in():
    target = PortfolioRuleTarget(
        alert_rule_id=1,
        user_id=1,
        user_email="demo@example.com",
        rule_key="conc",
        version=1,
        spec_json="{}",
    )
    rising = _metric_mail_payload(
        target,
        _fired(),
        metric="top1_weight",
        comparator=GT,
        observed=d("0.31"),
        threshold=d("0.20"),
        sustain_seconds=0,
        at=datetime(2026, 8, 18, tzinfo=UTC),
    )
    assert "above" in rising["subject"]
    assert "31.00%" in rising["subject"]


# -- the stored row's invariant ----------------------------------------------


def test_a_stored_metric_has_a_value_or_a_reason_and_never_both():
    """The invariant `domain/risk_model.Metric` enforces, preserved across the
    table -- which carries no CHECK, deliberately, so this is where it lives.

    Both directions, because the interesting one is "neither": a row with no value
    and no reason is a row that says a metric is missing without saying why, which
    is the thing migration 022 exists to make unwritable.
    """
    ok = StoredMetric(
        metric="hhi",
        metric_date=DAY,
        value=d("0.19"),
        unavailable_reason=None,
        n_obs=250,
        n_holdings=9,
        window_days=365,
        computed_at=datetime(2026, 8, 18, tzinfo=UTC),
    )
    assert ok.value == d("0.19")

    for value, reason in ((None, None), (d("0.19"), "insufficient_history")):
        with pytest.raises(ValueError):
            StoredMetric(
                metric="hhi",
                metric_date=DAY,
                value=value,
                unavailable_reason=reason,
                n_obs=None,
                n_holdings=None,
                window_days=None,
                computed_at=datetime(2026, 8, 18, tzinfo=UTC),
            )


# -- the dedup key -----------------------------------------------------------


def test_a_portfolio_dedup_key_writes_its_absence_rather_than_stringifying_it():
    """`str(None)` produced "None" and worked, which is the problem.

    A marker for absent must be written down. The two keys below must differ, and
    the portfolio one must not be the string an accident would produce.
    """
    common = dict(user_id=1, alert_rule_id=7, rule_version=1, trading_day=DAY, fire_ordinal=1)
    portfolio = dedup_key(instrument_id=None, **common)
    instrument = dedup_key(instrument_id=2, **common)
    assert portfolio != instrument
    assert portfolio != dedup_key(instrument_id="None", **common)  # type: ignore[arg-type]


# -- the daily cadence -------------------------------------------------------


def daily(day_offset: int, *, second: int = 0) -> Reading:
    """One reading a day, at 00:00:{second} UTC, severity above any threshold here."""
    moment = datetime(2026, 8, 18, 0, 0, second, tzinfo=UTC) + timedelta(days=day_offset)
    return Reading(at=moment, trading_day=DAY + timedelta(days=day_offset), severity=d("0.31"))


def sustained_rule(**overrides) -> Rule:
    params: dict = {
        "threshold": d("0.20"),
        "hysteresis": d("0.02"),
        "sustain_seconds": 259200,  # three days, Block 07 section 1.3's own example
        "cooldown_minutes": 1380,
        "max_per_trading_day": 1,
    }
    return Rule(**(params | overrides))


def test_a_three_day_sustain_window_fires_on_the_fourth_daily_reading():
    """Block 07 section 1.4's claim, at a daily rhythm, with the arithmetic stated.

    `sustain_seconds: 259200` is three times 86400 and the comparison is
    `reading.at - condition_met_since >= sustain_seconds`, so three *elapsed* days
    means four readings: the first starts the window and the fourth is 72 hours
    later. That is the correct reading of "sustained for three days" and it is not
    the one somebody counting mails will expect, which is why it is written down.
    """
    rule = sustained_rule()
    status = Status(trading_day=DAY)
    states = []
    for offset in range(4):
        decision = decide(rule, status, daily(offset))
        status = decision.status
        states.append((status.state, decision.notify))

    assert [s for s, _ in states] == [
        State.PENDING,
        State.PENDING,
        State.PENDING,
        State.FIRING,
    ]
    assert [n for _, n in states] == [False, False, False, True]


def test_the_same_rule_at_a_minute_rhythm_reaches_the_same_verdict():
    """Rhythm-independence, which is the actual claim rather than a corollary.

    The same rule fed minute readings across the same three days fires at the same
    *instant*, not after the same number of readings. If this ever stops holding,
    `condition_met_since` has been replaced by a counter somewhere.
    """
    rule = sustained_rule()
    status = Status(trading_day=DAY)
    start = datetime(2026, 8, 18, tzinfo=UTC)
    fired_at = None
    for minute in range(0, 3 * 24 * 60 + 1):
        moment = start + timedelta(minutes=minute)
        reading = Reading(at=moment, trading_day=moment.date(), severity=d("0.31"))
        decision = decide(rule, status, reading)
        status = decision.status
        if decision.notify and fired_at is None:
            fired_at = moment
    assert fired_at == start + timedelta(days=3)


def test_a_cooldown_of_exactly_one_day_skips_a_day_when_the_job_runs_early():
    """Why the seeded rule uses 1380 minutes and not 1440.

    Both durations are wall-clock, and `daily_bucket` does not fire at the same
    second every day. A run twenty seconds earlier than yesterday's sees
    23h59m50s elapsed, decides the cooldown has not passed, and sends nothing --
    so a rule that is still firing goes quiet for a day and the symptom reads as a
    broken state machine.

    This is not a bug in the engine and the test does not assert that it is. It
    pins the reason a daily rule's cooldown must be shorter than a day, so nobody
    "tidies" 1380 back up to a round 1440.
    """
    rule = sustained_rule(sustain_seconds=0, cooldown_minutes=1440)
    status = fire(rule, Status(trading_day=DAY), d("0.31"))
    assert status.state is State.FIRING
    # Fired at 01:00 on day 0 (see `fire`), so a run at 00:20 the next day is
    # 23h20m later -- under a round day, and the cooldown swallows it.
    early = decide(rule, status, daily(1, second=20))
    assert early.notify is False
    assert "cooldown" in early.reason

    # And with the seeded rule's own value, the same pair of instants notifies.
    forgiving = sustained_rule(sustain_seconds=0, cooldown_minutes=1380)
    status = fire(forgiving, Status(trading_day=DAY), d("0.31"))
    assert decide(forgiving, status, daily(1, second=20)).notify is True


def test_renotification_needs_the_metric_to_worsen_by_the_margin():
    """Block 07 section 1.5, at the rhythm it was designed for.

    A near-constant metric above its threshold would otherwise mail every day for
    as long as it stays there -- and somebody who gets twenty mails turns the
    feature off, which misses everything. Asserted across a day boundary, because
    `max_per_trading_day` is checked before the cooldown and would mask this
    within one day.
    """
    rule = sustained_rule(
        sustain_seconds=0, cooldown_minutes=0, renotify_on_worsening_by=d("0.02")
    )
    status = fire(rule, Status(trading_day=DAY), d("0.31"))
    assert status.last_notified_metric == d("0.31")

    unchanged = Reading(
        at=daily(1).at, trading_day=DAY + timedelta(days=1), severity=d("0.32")
    )
    assert decide(rule, status, unchanged).notify is False

    worse = Reading(at=daily(1).at, trading_day=DAY + timedelta(days=1), severity=d("0.34"))
    assert decide(rule, status, worse).notify is True
