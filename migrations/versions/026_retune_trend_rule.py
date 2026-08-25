"""026_retune_trend_rule -- version 2 of the concentration rule, because the ledger moved.

023 seeded `portfolio-concentration-dev` at `top1_weight gt 0.20` and wrote down exactly
why that number, in a paragraph that has now been falsified by 025:

    "Nine holdings give an equal-weight floor of 0.111 and the largest sits near a third,
    so 0.20 has roughly 0.10 of headroom either side."

and, load-bearing:

    "The ledger is append-only and this migration adds no transactions, so only prices
    move."

Unit 34 added transactions. Fifteen holdings give an equal-weight floor of 0.067 and the
largest weight measured 0.194, so the threshold is now **above** the metric rather than
0.10 below it: the rule sits in OK, `evaluate_trend_alerts` writes no state row at all
(`services/alerts` only writes when the decision differs from the current status), and the
daily path looks wired without ever having run. That is the failure mode 023 was written
to prevent, arriving from the other side -- and it is the mirror of migration 016's, where
a seeded reference of 61250.10 sat so far below spot that a 5% drawdown was unreachable.

023's own rule is the one being followed here: **a demo threshold has to be set from the
data rather than from the design.** 0.13 sits about 0.06 above the equal-weight floor and
about 0.06 below the largest holding, which is the same symmetric headroom 0.20 had
against the nine-holding ledger. It is set on structure and not on a point estimate: the
top holding's identity may change hands and prices are meant to move, but with fifteen
positions a largest weight in the high teens does not reach 0.13 from above without the
portfolio being genuinely rebalanced.

`hysteresis_abs` stays 0.02 and the whole `notify` block is unchanged. Only the number
that was derived from the ledger moves, because only the ledger moved.

## A new version, never an UPDATE

`alert_event.rule_version` records which version of a rule fired, so rule rows are kept
forever and a correction is a new row. This inserts version 2 and flips version 1's
`is_current` to false -- and the downgrade reverses exactly that, which is why it deletes
version 2 rather than rewriting version 1's spec back. Both directions retire before
they insert, because `UNIQUE (user_id, rule_key) WHERE is_current` is a partial index
and two current rows cannot coexist even for one statement.

The state row is deliberately **not** touched. `alert_state` is keyed on the rule id, and
the next `evaluate_trend_alerts` reads the current version and decides from the metric; a
migration reaching into the state machine's own table would be a second writer on it, and
ARCHITECTURE section 8 has a row about what that costs.

Revision ID: 026_retune_trend_rule
Revises: 025_seed_storage_instruments
"""

from __future__ import annotations

import json

from alembic import op

revision = "026_retune_trend_rule"
down_revision = "025_seed_storage_instruments"
branch_labels = None
depends_on = None

USER_ID = 1
RULE_KEY = "portfolio-concentration-dev"
NEW_VERSION = 2

# 023's spec with one number changed. Repeated in full rather than patched with
# `jsonb_set`, because a spec is validated as a whole against `alert_rule.v1.json` and a
# reader of this file should be able to see what version 2 actually says without opening
# the previous migration.
RULE_SPEC: dict[str, object] = {
    "type": "metric_threshold",
    "metric": "top1_weight",
    "scope": "portfolio",
    "comparator": "gt",
    "threshold": 0.13,
    "sustain_seconds": 0,
    "hysteresis_abs": 0.02,
    "notify": {
        "channel": "email",
        "cooldown_minutes": 1380,
        "max_per_trading_day": 1,
        "renotify_on_worsening_by": 0.02,
    },
}


def upgrade() -> None:
    # Retire first, insert second. `alert_rule` carries
    # `UNIQUE (user_id, rule_key) WHERE is_current`, so the old version has to leave
    # `is_current` before the new one can enter it -- the same ordering
    # `store/preferences.set_from_form` needs for the same reason, and the same one a
    # partial unique index always imposes.
    op.execute(
        f"""
        UPDATE alert_rule SET is_current = false
        WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'
          AND version <> {NEW_VERSION}
        """  # noqa: S608
    )
    spec = json.dumps(RULE_SPEC).replace("'", "''")
    op.execute(
        f"""
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        VALUES ({USER_ID}, '{RULE_KEY}', {NEW_VERSION}, true, '{spec}'::jsonb)
        ON CONFLICT (user_id, rule_key, version) DO NOTHING
        """  # noqa: S608  module-level constants, no user input
    )


def downgrade() -> None:
    # Delete first, then restore -- the mirror of upgrade's ordering, for the same
    # partial unique index. And version 2 is a **new row with a new id**, so once
    # `evaluate_trend_alerts` has run against it the `alert_state` and `alert_event`
    # rows pointing at that id make this DELETE fail. That is the same property 025 has
    # with bars and it is the right one: a downgrade that silently deleted a state
    # machine's history to make itself possible is worse than one that refuses.
    op.execute(
        f"""
        DELETE FROM alert_rule
        WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'
          AND version = {NEW_VERSION}
        """  # noqa: S608
    )
    op.execute(
        f"""
        UPDATE alert_rule SET is_current = true
        WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}' AND version = 1
        """  # noqa: S608
    )
