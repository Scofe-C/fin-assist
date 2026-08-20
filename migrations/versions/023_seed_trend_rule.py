"""023_seed_trend_rule -- one portfolio-scoped rule, so the daily path has work.

Design doc: Block 07 sections 1.2 and 1.3.

Unit 27 gives `metric_threshold` an evaluator. Nothing creates such a rule --
rule creation is unbuilt, blocked on whether a rule belongs to a user or to an
account -- so without this row the two new jobs run correctly over an empty set
and the acceptance proves nothing. That is this project's own recorded failure
mode: "in place means wired, not written", and a job with no rows to process is
written and not wired. Migration 016 is the precedent, seeding a `daily_bar` so
the evaluator's query would be the query the real poller later fed.

## Why `top1_weight` and not the design doc's example

Block 07 section 1.3 uses `avg_pairwise_corr gt 0.75`. On this ledger that never
crosses: nine open positions across five equity sectors, three USD coins and one
EUR coin land in the 0.3-0.5 range, so the seeded rule would sit in OK forever and
the path would look wired without ever having run. Unit 11 hit the mirror image of
this -- a seeded reference of 61250.10 sat so far below spot that a 5% drawdown was
unreachable -- and the lesson recorded there is that a demo threshold has to be set
from the data rather than from the design.

`top1_weight` is chosen for three properties, in order of importance:

  * **It needs no history.** `hhi` and `top1_weight` are same-day figures computed
    from the valuation, so they cannot report `insufficient_history` and the demo
    does not wait on a backfill of 60 sessions to do anything at all.
  * **The ledger is lopsided on purpose.** `fixtures/portfolio/demo_txns.jsonl`
    states it as a design property under `lopsided_on_purpose`, kept true against
    real prices when Unit 19 rebalanced the share counts. Nine holdings give an
    equal-weight floor of 0.111 and the largest sits near a third, so 0.20 has
    roughly 0.10 of headroom either side.
  * **The number is set on structure, not on a point estimate.**
    `tests/contract/test_risk_metrics.py` says outright that the demo prices are
    meant to change and that contract tests must not read them. The ledger is
    append-only and this migration adds no transactions, so only prices move; the
    top holding's identity can change hands between AAPL and BTCUSDT without the
    largest weight leaving the neighbourhood of 0.3.

`comparator: gt` so the stored `observed_metric` is the number a reader sees. An
`lt` rule is normalised by negating both sides, which is right for the state
machine and would make this row's event history read as negatives; the negation
path is covered by unit tests instead, where it belongs.

## The notify block, and one number that is deliberately not a round day

`cooldown_minutes` is 1380 -- twenty-three hours -- and not 1440. Both
`cooldown_minutes` and `sustain_seconds` are compared against wall-clock instants,
and a daily bucket does not fire at the same second every day. At exactly 1440 a
run twenty seconds earlier than yesterday's sees 23h59m50s elapsed, decides the
cooldown has not passed, and silently skips the day. `max_per_trading_day: 1` is
checked first and is already the once-a-day control, so the cooldown only has to be
short enough not to fight it.

`sustain_seconds` is 0, which means the rule fires as soon as it can and **not**
that it fires on the first evaluation. `OK -> PENDING` starts the sustain window
and `PENDING -> FIRING` is a separate transition, so two evaluations are needed
whatever the window says -- at a daily cadence, two days. Migration 016 met the
same shape from the other side, choosing `sustain_seconds = 60` so its acceptance
would read as three minute evaluations; the trend acceptance drives the evaluation
twice for the same reason, and
`tests/unit/test_trend_alerts.py::test_reaching_firing_takes_two_evaluations_even_with_no_sustain_window`
is what stops that being rediscovered.

A three-day sustain window is the more interesting behaviour and it is asserted in
unit tests over synthetic timestamps rather than seeded here; a demo that takes
three days to produce its first mail is a demo nobody runs, which is the same
argument 016 made for choosing a crypto instrument over an equity.

No `watchlist` row is needed, and that is not an omission. A portfolio-scoped rule
does not fan out over instruments, so `store/alerts.portfolio_rule_targets` joins
no watchlist at all -- the trap 016 and `scripts/seed_demo_portfolio.py` both
document, where a rule without a T1 row is invisible to the evaluator, does not
exist on this path.

Revision ID: 023_seed_trend_rule
Revises: 022_portfolio_metric_reason
"""

from __future__ import annotations

import json

from alembic import op

revision = "023_seed_trend_rule"
down_revision = "022_portfolio_metric_reason"
branch_labels = None
depends_on = None

USER_ID = 1

RULE_KEY = "portfolio-concentration-dev"
RULE_SPEC: dict[str, object] = {
    "type": "metric_threshold",
    "metric": "top1_weight",
    "scope": "portfolio",
    "comparator": "gt",
    "threshold": 0.20,
    "sustain_seconds": 0,
    # Absolute and not a percentage: these metrics are not all ratios of the same
    # thing, so a band expressed as a percentage of the threshold would mean
    # something different for a correlation than for a volatility. Two points of
    # weight is a real move for a nine-holding portfolio.
    "hysteresis_abs": 0.02,
    "notify": {
        "channel": "email",
        "cooldown_minutes": 1380,
        "max_per_trading_day": 1,
        # Without this the rule mails every day for as long as the weight stays
        # above 0.20, which for a near-constant metric is indefinitely -- the
        # noise Block 07 section 1.5 exists to prevent, and the reason it argues a
        # conservative default: somebody who gets twenty mails turns the feature
        # off, and that misses everything.
        "renotify_on_worsening_by": 0.02,
    },
}


def upgrade() -> None:
    spec = json.dumps(RULE_SPEC).replace("'", "''")
    op.execute(
        f"""
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        VALUES ({USER_ID}, '{RULE_KEY}', 1, true, '{spec}'::jsonb)
        ON CONFLICT (user_id, rule_key, version) DO NOTHING
        """  # noqa: S608  module-level constants, no user input
    )


def downgrade() -> None:
    # The same FK order as 016's downgrade: outbox rows reference alert_event,
    # alert_event and alert_state reference the rule.
    op.execute(
        f"""
        DELETE FROM outbox WHERE alert_event_id IN (
            SELECT e.id FROM alert_event e
            JOIN alert_rule r ON r.id = e.alert_rule_id
            WHERE r.user_id = {USER_ID} AND r.rule_key = '{RULE_KEY}'
        )
        """  # noqa: S608  module-level constants, no user input
    )
    op.execute(
        f"""
        DELETE FROM alert_event WHERE alert_rule_id IN (
            SELECT id FROM alert_rule
            WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'
        )
        """  # noqa: S608  module-level constants, no user input
    )
    op.execute(
        f"""
        DELETE FROM alert_state WHERE alert_rule_id IN (
            SELECT id FROM alert_rule
            WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'
        )
        """  # noqa: S608  module-level constants, no user input
    )
    op.execute(
        f"DELETE FROM alert_rule WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'"  # noqa: S608
    )
