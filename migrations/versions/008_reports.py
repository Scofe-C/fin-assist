"""008_reports — report · report_narrative。

docs/blocks/02-database.md §9。DDL only（见 007 的说明）。

facts 与 narrative 分离是这两张表的全部意义：facts 可单元测试，
narrative 可重生成而不改动任何数字，两者不一致在结构上不可能。

fk_delivered 必须在两张表都建好之后再 ALTER 加上——
report.delivered_narrative_id 指向 report_narrative，而 report_narrative
又指向 report，是一对循环引用。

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
    # status 的 facts_ready 中间态：数字先算好落库，LLM 挂了也不影响看数字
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

    # facts_version 存在就是为了让"A/B 对比只在同 facts_version 内有效"可被代码检查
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
