"""What a person may write into an `alert_rule`, and what is refused.

Every rule in this database was written by a migration until now. That is why this
module exists rather than a validator: there was no create path at all, so there was
nowhere for the refusals to live, and `schemas/alert_rule.v2.json` has no runtime
validator because the project carries no `jsonschema` dependency.

## The rule that shapes the rest: only what can be evaluated may be created

`capability` already answers whether a rule can be evaluated, over a closed six, and
a rule it calls anything but `EVALUATED` is skipped every minute with a log line. A
form that could write one would be a button that creates something guaranteed never
to fire -- and on the page it would render as a rule being watched, which is the
`INSUFFICIENT_DATA`-is-not-`OK` confusion with a person's intent behind it.

So this module offers the two evaluated types and refuses the rest, and it does it by
**calling `capability`** rather than by carrying its own list. A third type gaining an
evaluator opens it here with no edit, which is the direction the coupling should run.

## Units are the units the reader already sees

A threshold is typed in whatever `_render_metric` prints it in -- percent for four of
the six metrics and a bare ratio for the other two -- because a form whose unit
differs from the display's is how somebody writes 0.13 meaning 13% and gets a rule
that fires at 13 basis points. `METRIC_IS_PERCENT` is that fact, and it lives here
rather than in `services/alerts._METRIC_RENDERING` where it used to, so the form and
the mail cannot disagree about what a number means.

## Numbers cross into the spec as strings

`spec` is `jsonb` and every stored spec so far holds JSON numbers, written by a
migration from a Python literal. A number typed by a person cannot take that path:
`float()` is refused outside `domain/risk_model.py`, and `Decimal` is not JSON. So a
threshold is written as a string, which `services/alerts._decimal` already accepts and
documents ("Integers and strings only"), and which is what the money boundary asks for
everywhere else. The old numeric specs keep working because that function reads both.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from app.domain.alert_engine import (
    COMPARATORS,
    EVALUATED,
    EVALUATED_METRICS,
    EVALUATED_REFERENCES,
    capability,
    fans_out_over_instruments,
)

# Which metrics a person reads as a percentage. Four of the six; `avg_pairwise_corr`
# and `hhi` are ratios that are never spoken as percentages, and printing an HHI of
# 0.12 as "12%" would invite comparing it against a weight.
#
# Here rather than in `services/alerts` because two consumers now need it -- the mail
# that renders a fired alert and the form that writes the rule -- and the failure of a
# second copy is silent: a form in percent against a renderer in ratios produces a
# rule that fires a hundred times too early and a notification that says so correctly.
METRIC_IS_PERCENT: dict[str, bool] = {
    "avg_pairwise_corr": False,
    "es95_1d": True,
    "hhi": False,
    "portfolio_sigma_ann": True,
    "top1_weight": True,
    "var95_1d": True,
}

assert set(METRIC_IS_PERCENT) == set(EVALUATED_METRICS)

DRAWDOWN = "drawdown_from_ref"
METRIC_THRESHOLD = "metric_threshold"

# The types this form offers, derived from what can be evaluated rather than listed.
# `capability` needs a reference or a metric to answer, so each is asked with one it
# would accept; the question here is only about the type.
CREATABLE_TYPES = tuple(
    kind
    for kind in (DRAWDOWN, METRIC_THRESHOLD)
    if capability(
        kind,
        EVALUATED_REFERENCES[0] if fans_out_over_instruments(kind) else None,
        None if fans_out_over_instruments(kind) else EVALUATED_METRICS[0],
    )
    == EVALUATED
)

# A rule key is the identity of an alert -- it is in the URL, it is what `alert_event`
# rows are read back by, and it is what a person recognises the rule by a month later.
# So it is derived from a name they typed rather than generated, and normalised the way
# `domain/accounts.normalise_name` normalises an account's.
KEY_MAX = 60
_KEY_STRIP = re.compile(r"[^a-z0-9]+")

# Bounds on what a person may type. A threshold of zero fires permanently and one of
# 100% never fires; both are refusals rather than clamps, because silently moving
# somebody's number is worse than declining it.
SUSTAIN_MAX_SECONDS = 86_400
COOLDOWN_MINUTES = 60
MAX_PER_TRADING_DAY = 1

# The hysteresis, as a share of the threshold. Derived rather than asked for: it is
# the field nobody typing a rule has an opinion about, and a wrong one is invisible --
# too small and the alert flaps, too large and recovery never registers. One fifth is
# the ratio both seeded rules carry (0.01 against 0.05, 0.02 against 0.13 is a little
# under), so this is the existing judgement written down rather than a new one.
HYSTERESIS_SHARE = Decimal("0.2")
HYSTERESIS_MIN = Decimal("0.0001")

# Every way this refuses, as a closed set. The wire carries one of these or `created`,
# and both message catalogues carry a sentence per member.
INVALID_NAME = "invalid_name"
UNKNOWN_TYPE = "unknown_type"
UNKNOWN_REFERENCE = "unknown_reference"
UNKNOWN_METRIC = "unknown_metric"
UNKNOWN_COMPARATOR = "unknown_comparator"
INVALID_THRESHOLD = "invalid_threshold"
INVALID_SUSTAIN = "invalid_sustain"
ACCOUNT_REQUIRED = "account_required"
ACCOUNT_FORBIDDEN = "account_forbidden"

RULE_REFUSALS = (
    INVALID_NAME,
    UNKNOWN_TYPE,
    UNKNOWN_REFERENCE,
    UNKNOWN_METRIC,
    UNKNOWN_COMPARATOR,
    INVALID_THRESHOLD,
    INVALID_SUSTAIN,
    ACCOUNT_REQUIRED,
    ACCOUNT_FORBIDDEN,
)


def normalise_key(name: str) -> str:
    """A typed name as a rule key: lowercase, dashes, nothing else.

    Empty is a legitimate answer and the caller refuses it -- returning a placeholder
    would give two different names the same key, and a rule key is an identity.
    """
    return _KEY_STRIP.sub("-", name.strip().lower()).strip("-")[:KEY_MAX]


def _positive(raw: str) -> Decimal | None:
    """A typed number, or None if it is not one or is not above zero."""
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, ArithmeticError, ValueError):
        return None
    if not value.is_finite() or value <= 0:
        return None
    return value


def check_rule(
    *,
    name: str,
    rule_type: str,
    account_id: int | None,
    reference: str | None,
    metric: str | None,
    comparator: str | None,
    threshold: str,
    sustain_seconds: int,
) -> str | None:
    """The one refusal this rule earns, or None if it may be written.

    One token rather than a list, for the reason every other write path in this
    codebase returns one: the form redraws with a sentence, and a reader fixes the
    first thing wrong with it either way.
    """
    if not normalise_key(name):
        return INVALID_NAME
    if rule_type not in CREATABLE_TYPES:
        return UNKNOWN_TYPE
    if not 0 <= sustain_seconds <= SUSTAIN_MAX_SECONDS:
        return INVALID_SUSTAIN

    value = _positive(threshold)
    if value is None:
        return INVALID_THRESHOLD

    if fans_out_over_instruments(rule_type):
        # An instrument-scoped rule is about one account, and absent is refused
        # rather than read as "every account" -- `services/alerts._account_of` is
        # the enforcer at the read door and this is the same rule at the write door.
        if account_id is None:
            return ACCOUNT_REQUIRED
        if reference not in EVALUATED_REFERENCES:
            return UNKNOWN_REFERENCE
        # A drawdown is always a percentage, and one of 100% or more cannot happen.
        if value >= 100:
            return INVALID_THRESHOLD
        return None

    if account_id is not None:
        return ACCOUNT_FORBIDDEN
    if metric not in EVALUATED_METRICS:
        return UNKNOWN_METRIC
    if comparator not in COMPARATORS:
        return UNKNOWN_COMPARATOR
    if METRIC_IS_PERCENT[metric] and value >= 100:
        return INVALID_THRESHOLD
    return None


def _as_ratio(value: Decimal, *, is_percent: bool) -> Decimal:
    """A typed figure in its display unit, as the ratio a spec stores."""
    return value / 100 if is_percent else value


def build_spec(
    *,
    rule_type: str,
    account_id: int | None,
    reference: str | None,
    metric: str | None,
    comparator: str | None,
    threshold: str,
    sustain_seconds: int,
) -> dict[str, object]:
    """The `spec` a validated rule becomes. Call `check_rule` first.

    Every number leaves as a string, which `services/alerts._decimal` reads and which
    keeps a typed 0.05 from becoming 0.05000000000000000277 on the way through JSON.

    The shape is `schemas/alert_rule.v2.json`'s, field for field, because nothing
    validates that document at runtime and a spec that drifts from it is a rule the
    engine raises on rather than skips.
    """
    value = _positive(threshold)
    assert value is not None, "build_spec called on an unchecked rule"
    notify: dict[str, object] = {
        "channel": "email",
        "cooldown_minutes": COOLDOWN_MINUTES,
        "max_per_trading_day": MAX_PER_TRADING_DAY,
    }

    if fans_out_over_instruments(rule_type):
        ratio = _as_ratio(value, is_percent=True)
        return {
            "type": rule_type,
            "account_id": account_id,
            "ref": reference,
            "threshold_pct": _text(ratio),
            "hysteresis_pct": _text(_hysteresis(ratio)),
            "sustain_seconds": sustain_seconds,
            "notify": notify,
        }

    assert metric is not None
    ratio = _as_ratio(value, is_percent=METRIC_IS_PERCENT[metric])
    return {
        "type": rule_type,
        "metric": metric,
        "scope": "portfolio",
        "comparator": comparator,
        "threshold": _text(ratio),
        "hysteresis_abs": _text(_hysteresis(ratio)),
        "sustain_seconds": sustain_seconds,
        "notify": notify,
    }


def _hysteresis(threshold: Decimal) -> Decimal:
    """A share of the threshold, never zero -- the schema requires it above zero."""
    return max((threshold * HYSTERESIS_SHARE).quantize(HYSTERESIS_MIN), HYSTERESIS_MIN)


def _text(value: Decimal) -> str:
    """The one serialization, as `domain/money.serialize` does it.

    Not imported from there: that function is about money and this is a ratio, and the
    two agreeing today is not a reason to make one depend on the other.
    """
    return format(value.normalize(), "f")
