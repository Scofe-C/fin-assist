"""The two pieces between the state machine and SMTP. Zero I/O.

`dedup_key` is the exactly-one-mail guarantee written as a string, and
`build_message` is the rendering that has to work whether or not the narrative
job ever ran. Both are pure, so neither needs Postgres to be checked.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.alert_engine import InvalidRuleError
from app.services.alerts import _load_spec, _rule_from_spec, dedup_key
from app.services.outbox import build_message

BASE = {
    "user_id": 1,
    "alert_rule_id": 7,
    "rule_version": 1,
    "instrument_id": 2,
    "trading_day": date(2026, 8, 5),
    "fire_ordinal": 1,
}

SPEC_JSON = (
    '{"type": "drawdown_from_ref", "ref": "prev_close", "threshold_pct": 0.05, '
    '"sustain_seconds": 60, "hysteresis_pct": 0.01, '
    '"notify": {"channel": "email", "cooldown_minutes": 60, "max_per_trading_day": 1}}'
)

PAYLOAD = {
    "to": "dev@localhost",
    "subject": "[fin-assist] BTCUSDT is -6.00% below its reference",
    "rendered": "BTCUSDT (CRYPTO) FIRING",
    "narrative_status": "skipped",
}


# -- dedup_key ----------------------------------------------------------------


def test_the_same_firing_always_produces_the_same_key():
    """At-least-once delivery means the same evaluation really is replayed."""
    assert dedup_key(**BASE) == dedup_key(**BASE)


@pytest.mark.parametrize(
    ("field", "other"),
    [
        ("fire_ordinal", 2),
        ("trading_day", date(2026, 8, 6)),
        ("rule_version", 2),
        ("instrument_id", 3),
        ("alert_rule_id", 8),
        ("user_id", 2),
    ],
)
def test_every_component_changes_the_key(field: str, other):
    """Each of the six is in the hash for a reason, so dropping any one of them
    must break this test. `fire_ordinal` is the subtle one: without it the
    second legitimate notification of a trading day -- a renotification after
    the cooldown -- collides with the first and is silently never sent."""
    assert dedup_key(**BASE) != dedup_key(**{**BASE, field: other})


def test_the_key_carries_no_timestamp():
    """A clock in the key would make every replay unique, which is the same as
    having no deduplication at all. Guarded by the key being a pure function of
    its six arguments -- this test simply states the intent next to it."""
    assert dedup_key(**BASE) == dedup_key(**BASE)
    assert len(dedup_key(**BASE)) == 64


# -- spec parsing -------------------------------------------------------------


def test_thresholds_arrive_as_decimals():
    """The number in the JSON is 0.05. Through json.loads it would be a float,
    and from there every comparison against a price is a float comparison."""
    rule = _rule_from_spec(_load_spec(SPEC_JSON))
    assert isinstance(rule.threshold, Decimal)
    assert rule.threshold == Decimal("0.05")
    assert rule.hysteresis == Decimal("0.01")
    assert rule.sustain_seconds == 60
    assert rule.max_per_trading_day == 1
    assert rule.renotify_on_worsening_by is None


def test_a_spec_with_no_hysteresis_is_rejected():
    """The engine refuses it too. Two guards because they catch it at different
    times: the schema guards what gets written, this guards what gets read."""
    spec = _load_spec(SPEC_JSON)
    del spec["hysteresis_pct"]
    with pytest.raises(InvalidRuleError):
        _rule_from_spec(spec)


def test_a_trend_spec_uses_the_absolute_hysteresis():
    """Block 07's metric_threshold expresses hysteresis in absolute terms,
    because a correlation moving 0.75 to 0.70 is awkward as a percentage. Same
    engine, different field name."""
    spec = _load_spec(
        '{"type": "metric_threshold", "metric": "avg_pairwise_corr", "scope": "portfolio", '
        '"comparator": "gt", "threshold": 0.8, "sustain_seconds": 0, "hysteresis_abs": 0.05, '
        '"notify": {"channel": "email", "cooldown_minutes": 1440, "max_per_trading_day": 1, '
        '"renotify_on_worsening_by": 0.10}}'
    )
    rule = _rule_from_spec(spec)
    assert rule.hysteresis == Decimal("0.05")
    assert rule.renotify_on_worsening_by == Decimal("0.10")


# -- rendering ----------------------------------------------------------------


def test_the_template_is_sent_on_its_own():
    """The narrative job does not exist and is allowed to fail when it does.
    A risk notification never waits on language generation."""
    message = build_message(PAYLOAD)
    assert message["To"] == "dev@localhost"
    assert message.get_content().strip() == "BTCUSDT (CRYPTO) FIRING"


def test_a_ready_narrative_is_appended():
    message = build_message({**PAYLOAD, "narrative_status": "ready", "narrative": "Context."})
    assert message.get_content().strip().endswith("Context.")


@pytest.mark.parametrize("status", ["pending", "failed", "skipped"])
def test_an_unready_narrative_is_left_out_even_if_text_is_present(status: str):
    """The status decides, not the presence of text. A half-written narrative
    from a failed generation is still text."""
    message = build_message({**PAYLOAD, "narrative_status": status, "narrative": "Half a s"})
    assert "Half a s" not in message.get_content()


def test_every_refusal_has_a_sentence_to_log():
    """`_SKIP_MESSAGES` is looked up *inside* the log call in `_read`.

    A missing key therefore raises where the exception has nowhere useful to go:
    it escapes the per-target handler and takes the whole evaluation down, so one
    unsupported rule becomes a dead job and every other alert stops with it.

    `services/alerts` asserts this at import too. The assert is the one that fires
    in production; this is the one that fires in CI, and neither is redundant --
    `python -O` strips the first.
    """
    from app.domain.alert_engine import CAPABILITIES, EVALUABILITY_VERDICTS, EVALUATED
    from app.services.alerts import _SKIP_MESSAGES

    assert set(_SKIP_MESSAGES) == set(EVALUABILITY_VERDICTS) - {EVALUATED}
    # And against the narrower tuple in the other direction, so the day somebody swaps
    # this back to `CAPABILITIES` it fails here rather than in the worker: the verdict
    # that is not in it is exactly the one a page and a log line would lose.
    assert set(_SKIP_MESSAGES) - set(CAPABILITIES) != set()

