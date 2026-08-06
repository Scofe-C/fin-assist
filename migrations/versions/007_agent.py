"""007_agent — agent_run · agent_tool_call · conversation · message · user_preference。

docs/blocks/02-database.md §7、§8。

⚠️ **本 migration 起（007–011）只建 DDL，不写任何 CRUD / repository / Pydantic 模型。**
schema 不产生代码路径，现在写是零成本；写访问代码就是投机抽象了（02-database.md:799）。

agent_tool_call.result 存完整返回值——这是可复现性的全部。没有它，
"为什么 agent 那次说组合风险高"永远查不出来：你只有输出，没有输入。
result_bytes 用于监控上下文膨胀：某个 tool 返回值悄悄变大是 token 成本失控的头号原因。

budget 随 run 存档而非只读 config：调了上限之后，旧 run 的 budget_exceeded 才解释得通。

user_preference 的三条 CHECK 把"来源"和"推断强度"两个正交维度钉死；
source='default' 且 seen_at IS NULL 的偏好禁止称为"用户偏好"（CLAUDE.md Do Not）。

Revision ID: 007_agent
Revises: 006_infra
"""

from __future__ import annotations

from alembic import op

revision = "007_agent"
down_revision = "006_infra"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agent_run (
          id             bigserial PRIMARY KEY,
          user_id        int  NOT NULL REFERENCES app_user(id),
          trigger        text NOT NULL CHECK (trigger IN ('chat','report','eval')),
          trace_id       text NOT NULL,
          prompt_version text NOT NULL,
          toolset_version text NOT NULL,
          skillset_version text,
          model          text NOT NULL,
          model_params   jsonb NOT NULL,
          tokens_in      int NOT NULL DEFAULT 0,
          tokens_out     int NOT NULL DEFAULT 0,
          tokens_cached  int NOT NULL DEFAULT 0,
          cost_usd       numeric(12,6) NOT NULL DEFAULT 0,
          tool_call_count int NOT NULL DEFAULT 0,
          wall_ms        int,
          outcome        text NOT NULL CHECK (outcome IN
                           ('completed','budget_exceeded','tool_loop','tool_error',
                            'model_error','refused')),
          budget         jsonb NOT NULL,
          verification_passed boolean,
          verification_failures jsonb,
          annotation_coverage ratio,
          llm_trace      jsonb,
          error          text,
          started_at     timestamptz NOT NULL DEFAULT now(),
          finished_at    timestamptz
        )
    """)

    op.execute("""
        CREATE TABLE agent_tool_call (
          id            bigserial PRIMARY KEY,
          agent_run_id  bigint NOT NULL REFERENCES agent_run(id),
          seq           int    NOT NULL,
          tool_name     text   NOT NULL,
          args          jsonb  NOT NULL,
          result        jsonb,
          result_bytes  int    NOT NULL DEFAULT 0,
          error         text,
          duration_ms   int,
          UNIQUE (agent_run_id, seq)
        )
    """)
    op.execute("CREATE INDEX ON agent_tool_call (agent_run_id, seq)")

    # preference_snapshot：Thread 开始时快照 active 偏好，session 内不可变
    op.execute("""
        CREATE TABLE conversation (
          id           bigserial PRIMARY KEY,
          user_id      int NOT NULL REFERENCES app_user(id),
          title        text,
          summary      text,
          summary_upto_message_id bigint,
          summarizer_version text,
          preference_snapshot jsonb NOT NULL DEFAULT '{}',
          skillset_version text,
          created_at   timestamptz NOT NULL DEFAULT now(),
          updated_at   timestamptz NOT NULL DEFAULT now()
        )
    """)

    # message 存真实发生的对话；压缩绝不修改这张表，build_context() 每次从它推导
    op.execute("""
        CREATE TABLE message (
          id              bigserial PRIMARY KEY,
          conversation_id bigint NOT NULL REFERENCES conversation(id),
          seq             int    NOT NULL,
          role            text   NOT NULL CHECK (role IN ('user','assistant','system')),
          content         text   NOT NULL,
          agent_run_id    bigint REFERENCES agent_run(id),
          token_estimate  int,
          created_at      timestamptz NOT NULL DEFAULT now(),
          UNIQUE (conversation_id, seq)
        )
    """)

    op.execute("""
        CREATE TABLE user_preference (
          id            bigserial PRIMARY KEY,
          user_id       int  NOT NULL REFERENCES app_user(id),
          pref_key      text NOT NULL,
          pref_value    jsonb NOT NULL,
          source        text NOT NULL CHECK (source IN ('default','form','chat')),
          inference_strength text CHECK (inference_strength IN ('stated','inferred')),
          status        text NOT NULL CHECK (status IN
                          ('proposed','active','rejected','superseded')),
          seen_at       timestamptz,
          evidence_message_id bigint REFERENCES message(id),
          evidence_quote text,
          superseded_by_id bigint REFERENCES user_preference(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          activated_at  timestamptz,
          rejected_at   timestamptz,

          CONSTRAINT evidence_required CHECK (
            source <> 'chat' OR evidence_message_id IS NOT NULL),
          CONSTRAINT strength_only_for_chat CHECK (
            (source = 'chat') = (inference_strength IS NOT NULL)),
          CONSTRAINT default_is_active CHECK (
            source <> 'default' OR status IN ('active','superseded'))
        )
    """)
    op.execute("CREATE UNIQUE INDEX ON user_preference (user_id, pref_key) WHERE status = 'active'")
    op.execute(
        "CREATE UNIQUE INDEX ON user_preference (user_id, pref_key) WHERE status = 'proposed'"
    )


def downgrade() -> None:
    for table in (
        "user_preference",
        "message",
        "conversation",
        "agent_tool_call",
        "agent_run",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
