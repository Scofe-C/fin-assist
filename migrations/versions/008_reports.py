"""008_reports -- report, report_narrative.

Design doc: Block 02 section 9. DDL only (see 007).

Separating facts from narrative is the entire point of these two tables: facts
are unit-testable, narrative can be regenerated without touching a single
number, and a disagreement between the two is structurally impossible because
every number in the narrative has to come from facts.

fk_delivered is added by ALTER after both tables exist:
report.delivered_narrative_id points at report_narrative, which points back at
report -- a circular reference.

Revision ID: 008_reports
Revises: 007_agent
"""

from __future__ import annotations

from alembic import op

revision = "008_reports"
down_revision = "007_agent"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The facts_ready intermediate status: the numbers land first, so a failed
    # LLM call does not stop you seeing them.
    op.execute("""
        CREATE TABLE report (
          id             bigserial PRIMARY KEY,
          user_id        int  NOT NULL REFERENCES app_user(id),
          period_kind    text NOT NULL CHECK (period_kind IN ('weekly','monthly')),
          period_start   date NOT NULL,
          period_end     date NOT NULL,
          facts          jsonb NOT NULL,
          facts_version  text  NOT NULL,
          status         text NOT NULL DEFAULT 'pending'
                           CHECK (status IN ('pending','facts_ready','published','failed')),
          delivered_narrative_id bigint,
          published_at   timestamptz,
          created_at     timestamptz NOT NULL DEFAULT now(),
          UNIQUE (user_id, period_kind, period_start)
        )
    """)

    # facts_version exists so that "A/B comparison is only valid within one
    # facts_version" can be checked by code rather than remembered.
    op.execute("""
        CREATE TABLE report_narrative (
          id               bigserial PRIMARY KEY,
          report_id        bigint NOT NULL REFERENCES report(id),
          version          int    NOT NULL,
          facts_version    text   NOT NULL,
          prompt_version   text   NOT NULL,
          skillset_version text,
          model            text   NOT NULL,
          narrative        text   NOT NULL,
          agent_run_id     bigint REFERENCES agent_run(id),
          created_at       timestamptz NOT NULL DEFAULT now(),
          UNIQUE (report_id, version)
        )
    """)

    op.execute("""
        ALTER TABLE report ADD CONSTRAINT fk_delivered
          FOREIGN KEY (delivered_narrative_id) REFERENCES report_narrative(id)
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS report DROP CONSTRAINT IF EXISTS fk_delivered")
    for table in ("report_narrative", "report"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
