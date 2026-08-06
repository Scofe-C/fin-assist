"""007_agent -- agent_run, agent_tool_call, conversation, message, user_preference.

Design doc: Block 02 sections 7 and 8.

From here through 011 the tables are DDL only: no CRUD, no repository, no
Pydantic models, not one line of access code. Schema costs nothing because it
produces no code path; access code written before its block would be
speculative abstraction.

agent_tool_call.result stores the complete return value, and that is the whole
of reproducibility. Without it "why did the agent say portfolio risk was high
that time" is permanently unanswerable: you have the output but not the input.
result_bytes exists to monitor context bloat -- a tool's return value quietly
growing is the number-one cause of runaway token cost.

budget is archived with the run rather than read from config, so that after the
limits are raised an old run's budget_exceeded still makes sense.

The three CHECKs on user_preference nail down source (channel) and
inference_strength (evidence strength) as orthogonal dimensions. A preference
with source='default' and seen_at IS NULL must never be called a user
preference.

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

    # preference_snapshot: active preferences are snapshotted when a thread
    # starts and are immutable for the session.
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

    # message holds the conversation as it actually happened. Compaction never
    # modifies this table; build_context() re-derives from it every time.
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
