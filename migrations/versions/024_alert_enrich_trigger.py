"""024_alert_enrich_trigger -- a fourth value for agent_run.trigger.

Design doc: Block 07 section 1.6. `enrich_alert_narrative` opens a run like any
other driver, and its trigger is the fourth thing a turn can be started by --
the first one that is not a person or a test.

The CHECK is the reason this is a migration rather than a constant change. Three
tables of triggers have to agree: this one, `agent/llm/factory.TRIGGER_PROVIDERS`
and `agent/budget.PRESETS`, both of which document themselves as total over this
constraint. A trigger present in two of the three is a run that either cannot be
priced or cannot be stored, and only the third of those failures is loud.

Dropping and recreating rather than adding a second CHECK: two constraints on one
column both have to pass, so the narrower one would keep refusing and the error
would name a constraint nobody had just edited.

Revision ID: 024_alert_enrich_trigger
Revises: 023_seed_trend_rule
"""

from __future__ import annotations

from alembic import op

revision = "024_alert_enrich_trigger"
down_revision = "023_seed_trend_rule"
branch_labels = None
depends_on = None

TRIGGERS = ("chat", "report", "eval", "alert_enrich")


def upgrade() -> None:
    op.execute("ALTER TABLE agent_run DROP CONSTRAINT agent_run_trigger_check")
    op.execute(
        "ALTER TABLE agent_run ADD CONSTRAINT agent_run_trigger_check "
        "CHECK (trigger IN ('chat','report','eval','alert_enrich'))"
    )


def downgrade() -> None:
    # Rows have to go before the constraint can narrow, and deleting an
    # `agent_run` is not the same shape of loss as deleting a price: the run is
    # the audit record of a model call that really happened. So it is deleted
    # here loudly and only here, in a downgrade that is by definition discarding
    # the feature that wrote it -- and the tool calls go first, because they
    # reference it.
    op.execute(
        "DELETE FROM agent_tool_call WHERE agent_run_id IN "
        "(SELECT id FROM agent_run WHERE trigger = 'alert_enrich')"
    )
    op.execute("DELETE FROM agent_run WHERE trigger = 'alert_enrich'")
    op.execute("ALTER TABLE agent_run DROP CONSTRAINT agent_run_trigger_check")
    op.execute(
        "ALTER TABLE agent_run ADD CONSTRAINT agent_run_trigger_check "
        "CHECK (trigger IN ('chat','report','eval'))"
    )
