"""029_alert_rule_account -- the account an instrument-scoped rule is about.

`alert_rule.spec` gains `account_id`, per `schemas/alert_rule.v2.json`: required for
every instrument-scoped type, forbidden for `metric_threshold`. Nothing validates that
document at runtime, so the enforcing copy is `services/alerts._account_of` and this
migration is what stops it refusing the one rule that exists.

## Why the account is required rather than optional

An instrument-scoped rule fans out over T1 **intersected with what its account holds**.
An absent account would make that intersection silently the whole watchlist, which is a
marker for missing being read as a value -- the failure this codebase has already paid
for twice. There is no "every account" spelling and there is not meant to be: a person
who wants two accounts watched writes two rules, and each one's notification can then
say which account it is about.

## Why this is written out rather than distributed by a loop

The plan for this unit said existing rules would be distributed the way 020 distributed
`txn.account_id` -- assign to the account that holds the instrument. That does not
survive contact with the schema: `alert_rule` has **no `instrument_id`**. A rule fans
out over the whole T1 watchlist, so "the account holding the instrument" is not a single
value for a rule, and a tie-break on quantity would be exactly the invented answer
ARCHITECTURE.md section 6 refuses for a chain of corrections -- a plausible net answer
that is wrong.

Measured instead. There is one instrument-scoped rule in the database, it is seed data,
and T1 holds one instrument: BTCUSDT, which accounts 2 (0.05) and 3 (0.58) both hold.
So the answer is a decision rather than a derivation, and 026's precedent applies: name
the rule, write the new version's spec in full, and say why. Account **3, Crypto
exchange** -- it carries 0.58 of the 0.63 held, and this rule is a crypto-drawdown demo.

A second version rather than a `jsonb_set` on version 1, because `alert_rule` is
versioned and `alert_event.rule_version` references what fired. Editing the current row
would rewrite what past events were evaluated under.

Revision ID: 029_alert_rule_account
Revises: 028_conversation_toolset
"""

from __future__ import annotations

import json

from alembic import op

revision = "029_alert_rule_account"
down_revision = "028_conversation_toolset"
branch_labels = None
depends_on = None

USER_ID = 1
RULE_KEY = "btc-drawdown-dev"
NEW_VERSION = 2

# 016's spec with one field added. Repeated in full for 026's reason: a reader of this
# file should see what version 2 says without opening the migration that wrote version 1.
ACCOUNT_ID = 3
RULE_SPEC: dict[str, object] = {
    "type": "drawdown_from_ref",
    "account_id": ACCOUNT_ID,
    "ref": "prev_close",
    "threshold_pct": 0.05,
    "hysteresis_pct": 0.01,
    "sustain_seconds": 60,
    "notify": {
        "channel": "email",
        "cooldown_minutes": 60,
        "max_per_trading_day": 1,
    },
}


def upgrade() -> None:
    # Retire first, insert second: `UNIQUE (user_id, rule_key) WHERE is_current` means
    # the old version has to leave `is_current` before the new one can enter it. Same
    # ordering as 026, and as any partial unique index imposes.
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
    # Delete then restore, the mirror of upgrade. Version 2 is a new row with a new id,
    # so once the evaluator has run against it the `alert_state` and `alert_event` rows
    # pointing at that id make this DELETE fail -- which is 026's property and the right
    # one. A downgrade that deleted a state machine's history to make itself possible is
    # worse than one that refuses.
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
