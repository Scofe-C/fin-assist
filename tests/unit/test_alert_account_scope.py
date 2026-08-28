"""`_account_of`: which account a rule is about, and the two ways it refuses.

Pure, no database. The account lives in `alert_rule.spec` rather than in a column, and
`schemas/alert_rule.v2.json` is the document that says so -- but **nothing validates that
document at runtime**: there is no jsonschema dependency anywhere in the project. So this
function is the only copy that can refuse anything, and these are the refusals.
"""

from __future__ import annotations

import pytest

from app.domain.alert_engine import InvalidRuleError
from app.services.alerts import _account_of

DRAWDOWN = {"type": "drawdown_from_ref", "ref": "prev_close"}
METRIC = {"type": "metric_threshold", "metric": "hhi"}


def test_an_instrument_scoped_rule_carries_its_account():
    assert _account_of({**DRAWDOWN, "account_id": 3}) == 3


def test_a_portfolio_scoped_rule_carries_none():
    """A portfolio spans accounts, so `None` here is the answer and not a gap.

    The same shape as `evaluability`'s `calendar_coverage`, which is None exactly when
    the rule has no venue: a question that does not apply gets no value rather than a
    fabricated one.
    """
    assert _account_of(METRIC) is None


def test_an_absent_account_is_refused_rather_than_read_as_every_account():
    """The refusal this function exists for.

    The fan-out set is T1 intersected with what the account holds, so a spec with no
    account would make that intersection silently the whole watchlist -- a marker for
    missing behaving as a value, which is the failure this codebase has paid for twice.
    There is no "all accounts" spelling and there is not meant to be: two accounts
    watched means two rules, and each notification can then say which one it is about.
    """
    with pytest.raises(InvalidRuleError):
        _account_of(DRAWDOWN)


def test_a_portfolio_rule_carrying_an_account_is_refused_too():
    """The other direction, and it is not symmetric decoration.

    `portfolio_metric` has no account dimension, so an account on a `metric_threshold`
    rule is a scope the evaluator cannot honour. Accepting and ignoring it would put a
    number on a page under a heading naming an account it was never narrowed to.
    """
    with pytest.raises(InvalidRuleError):
        _account_of({**METRIC, "account_id": 3})


@pytest.mark.parametrize("kind", ["vol_normalized_drop", "limit_proximity", "nonsense"])
def test_an_unevaluated_or_unknown_type_still_needs_an_account(kind: str):
    """`fans_out_over_instruments` defaults an unknown type to fanning out, and the
    account requirement follows it rather than being decided a second time.

    A type with no evaluator is still an instrument-scoped rule that a page renders and
    that somebody will one day write an evaluator for. Letting it skip the account would
    make that evaluator's first run the moment the omission is discovered.
    """
    with pytest.raises(InvalidRuleError):
        _account_of({"type": kind})
