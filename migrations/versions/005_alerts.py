"""005_alerts -- alert_rule, alert_state, alert_event.

Design doc: Block 02 section 5.

Three things that must not change:

1. Editing a rule means inserting a new version; old versions are kept
   forever. The partial unique index on is_current guarantees one live version
   per rule_key. Old versions have to survive because alert_event.rule_version
   points at them -- otherwise there is no way to explain what threshold an
   alert three months ago fired on, and that explanation is the precondition
   for eval replay.

2. alert_state.condition_met_since is a timestamp, not a counter. The test is
   now() - condition_met_since >= sustain_seconds, which is why the evaluation
   cadence (30s / 60s / 120s) is a pure performance dial: changing it does not
   change alert semantics. If changing the cadence ever changes alert
   behaviour, that is a bug.

3. Portfolio-level alerts use instrument_id IS NULL plus UNIQUE NULLS NOT
   DISTINCT, not a sentinel row. A sentinel does not remove the branch, it just
   moves it -- from alert queries (about five places) to instrument queries
   (a dozen, growing with every feature). Requires PG 15+; we are on 16/17.

Revision ID: 005_alerts
Revises: 004_risk_model
"""

from __future__ import annotations

from alembic import op

revision = "005_alerts"
down_revision = "004_risk_model"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # spec conforms to schemas/alert_rule.v1.json
    op.execute("""
        CREATE TABLE alert_rule (
          id         bigserial PRIMARY KEY,
          user_id    int  NOT NULL REFERENCES app_user(id),
          rule_key   text NOT NULL,
          version    int  NOT NULL,
          is_current boolean NOT NULL DEFAULT true,
          spec       jsonb NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (user_id, rule_key, version)
        )
    """)
    op.execute("CREATE UNIQUE INDEX ON alert_rule (user_id, rule_key) WHERE is_current")

    # INSUFFICIENT_DATA is an absorbing state, not an error state: entering it
    # snapshots the previous state into state_before_insufficient and recovery
    # returns there rather than resetting to OK. Otherwise one provider blip
    # throws away an entire PENDING timer.
    op.execute("""
        CREATE TABLE alert_state (
          alert_rule_id  bigint NOT NULL REFERENCES alert_rule(id),
          instrument_id  int    NULL REFERENCES instrument(id),
          state          text   NOT NULL CHECK (state IN
                           ('OK','PENDING','FIRING','ACKED','RESOLVED','INSUFFICIENT_DATA')),
          state_before_insufficient text,
          condition_met_since timestamptz,
          trading_day    date NOT NULL,
          fire_count_today int NOT NULL DEFAULT 0,
          last_fired_at  timestamptz,
          last_notified_metric ratio,
          updated_at     timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT alert_state_uq UNIQUE NULLS NOT DISTINCT (alert_rule_id, instrument_id)
        )
    """)
    op.execute("CREATE INDEX ON alert_state (state) WHERE state IN ('PENDING','FIRING')")

    # An audit table with three consumers: the report's "fired N times this
    # month", the UI history timeline, and eval replay. alert_state alone (the
    # current state) is not enough for any of them.
    op.execute("""
        CREATE TABLE alert_event (
          id              bigserial PRIMARY KEY,
          alert_rule_id   bigint NOT NULL REFERENCES alert_rule(id),
          rule_version    int    NOT NULL,
          instrument_id   int    NULL REFERENCES instrument(id),
          from_state      text NOT NULL,
          to_state        text NOT NULL,
          observed_price  px,
          observed_metric ratio,
          reason          text,
          trace_id        text NOT NULL,
          occurred_at     timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ON alert_event (occurred_at DESC)")
    op.execute("CREATE INDEX ON alert_event (alert_rule_id, occurred_at DESC)")


def downgrade() -> None:
    for table in ("alert_event", "alert_state", "alert_rule"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
