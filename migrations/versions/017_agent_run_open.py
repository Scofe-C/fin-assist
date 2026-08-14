"""017_agent_run_open -- let a run exist before it has an outcome.

`agent_run.outcome` was `text NOT NULL` with no default, so a row could not be
inserted until the turn was over. Every other column in the table says the
opposite was intended: `started_at` defaults to `now()`, `finished_at` is
nullable, and `TurnStore.begin_run(spec) -> int` hands back an id that
`agent_tool_call.agent_run_id` references while the turn is still running. The
table was written to be opened and then closed; only this one constraint made
that impossible. Nobody noticed because 007 through 011 are DDL only and nothing
has ever written the table.

`core.py` had already reasoned about the state this migration creates, and
called it the thing to avoid:

    an exception path that skips `_finish` leaves a row with no outcome and no
    `finished_at` -- a run that neither succeeded nor failed, and invisible to
    every count built on that column.

Which is right about the *cause* and wrong about the representation. That row is
not a defect to be prevented at the schema level; it is the only honest record
of a process that died mid-turn, and it is exactly "missing is not zero" applied
to the agent loop. Forbidding it does not stop runs from dying -- it stops them
from being counted. `started_at` minus `finished_at` is how you find out that a
worker is being killed halfway through, and under NOT NULL that query has no
rows to find because the insert never happened.

The alternatives were considered and are worse:

  write the whole row at `finish`   A crashed process leaves no trace at all,
                                    so "how many runs started" becomes
                                    unanswerable, and a long run is invisible
                                    until it ends.
  insert a placeholder outcome      A crash then reads as whichever value was
                                    chosen. `core.py` argues at length that
                                    collapsing distinct failures into one value
                                    destroys the graph that would tell you which
                                    is happening; seeding that collapse from the
                                    schema is the same mistake earlier.

NULL therefore means "running, or the process died". A caller that wants only
settled runs asks for `outcome IS NOT NULL`, which is the same discipline
`portfolio_metric.value` and `alerts.available` already follow.

The CHECK is rewritten rather than dropped: a NOT NULL column's CHECK does not
admit NULL, and leaving the old one in place would have made the new nullability
unusable while looking correct.

Revision ID: 017_agent_run_open
Revises: 016_seed_alert_rule
"""

from __future__ import annotations

from alembic import op

revision = "017_agent_run_open"
down_revision = "016_seed_alert_rule"
branch_labels = None
depends_on = None

OUTCOMES = ("completed", "budget_exceeded", "tool_loop", "tool_error", "model_error", "refused")
_VALUES = ", ".join(f"'{value}'" for value in OUTCOMES)


def upgrade() -> None:
    op.execute("ALTER TABLE agent_run ALTER COLUMN outcome DROP NOT NULL")

    # The constraint name Postgres generated for the inline CHECK in 007.
    op.execute("ALTER TABLE agent_run DROP CONSTRAINT agent_run_outcome_check")
    op.execute(
        f"ALTER TABLE agent_run ADD CONSTRAINT agent_run_outcome_check "
        f"CHECK (outcome IS NULL OR outcome IN ({_VALUES}))"
    )

    op.execute(
        "COMMENT ON COLUMN agent_run.outcome IS "
        "'NULL means the run is still open: either in flight, or the process died "
        "before finishing it. Ask for outcome IS NOT NULL to count settled runs.'"
    )

    # Finding the open runs is the only reason the column was made nullable, so
    # the index that makes that query cheap belongs in the same migration.
    op.execute(
        "CREATE INDEX agent_run_open_idx ON agent_run (started_at) WHERE outcome IS NULL"
    )


def downgrade() -> None:
    # An open run cannot be represented once the column is NOT NULL again, and
    # there is no honest value to give it. Abandoning them is the only option,
    # and doing it loudly beats inventing an outcome that will be counted.
    op.execute("DROP INDEX IF EXISTS agent_run_open_idx")
    # The children first: agent_tool_call.agent_run_id is a plain FK with no
    # cascade, so deleting the runs on their own fails on the reference.
    op.execute(
        "DELETE FROM agent_tool_call WHERE agent_run_id IN "
        "(SELECT id FROM agent_run WHERE outcome IS NULL)"
    )
    op.execute("DELETE FROM agent_run WHERE outcome IS NULL")
    op.execute("ALTER TABLE agent_run DROP CONSTRAINT agent_run_outcome_check")
    op.execute(
        f"ALTER TABLE agent_run ADD CONSTRAINT agent_run_outcome_check "
        f"CHECK (outcome IN ({_VALUES}))"
    )
    op.execute("ALTER TABLE agent_run ALTER COLUMN outcome SET NOT NULL")
