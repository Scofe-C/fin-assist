"""006_infra — job · outbox。

docs/blocks/02-database.md §6，docs/blocks/01-infra-scheduling.md §2。

必须排在 005 之后：outbox.alert_event_id 有 FK 指向 alert_event。

Postgres 兼作 job queue 而非引 Celery，决定性理由是**邮件必须 exactly-once**：
outbox 与 queue 同库同事务，直接消灭"任务执行了但邮件没排队 / 邮件发了两遍"
这一整类 bug。

两条幂等实现，都靠唯一约束，没有别的机制：
  job.idempotency_key UNIQUE      同一分钟只评估一次（进程重启、时钟回拨、
                                   两个 worker 副本同时存在都不会重复）
  outbox.dedup_key    UNIQUE      重复 insert 撞唯一约束即 no-op

⚠️ idempotency_key 是**全局 UNIQUE 而非按 kind**。所以每个 job kind 入队时
必须带 'kind:bucket' 前缀（如 'evaluate_alerts:2026-08-05T14:23Z'），
否则第二个定时 job 就会和第一个撞键。文档只用一个例子隐含了这条约定，
已在 01 §11 登记为待升格为明文规则。

两个 partial index 是热路径：job 每分钟被扫，outbox 每 30 秒被扫。

Revision ID: 006_infra
Revises: 005_alerts
"""

from __future__ import annotations

from alembic import op

revision = "006_infra"
down_revision = "005_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE job (
          id            bigserial PRIMARY KEY,
          kind          text NOT NULL,
          payload       jsonb NOT NULL,
          traceparent   text NOT NULL,
          idempotency_key text UNIQUE,
          trading_day   date,
          run_after     timestamptz NOT NULL DEFAULT now(),
          attempts      int NOT NULL DEFAULT 0,
          max_attempts  int NOT NULL DEFAULT 5,
          state         text NOT NULL DEFAULT 'queued'
                          CHECK (state IN ('queued','running','done','failed','dead')),
          locked_by     text, locked_at timestamptz,
          created_at    timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ON job (state, run_after) WHERE state = 'queued'")

    # payload.rendered 写入时就已完整，可立即发送；payload.narrative 可省略。
    # 写入时 next_attempt_at = now + 20s，给 enrich_alert_narrative 一个窗口；
    # 到点未就绪就发纯模板版——风险通知永不因语言生成失败而丢失。
    op.execute("""
        CREATE TABLE outbox (
          id            bigserial PRIMARY KEY,
          dedup_key     text NOT NULL UNIQUE,
          channel       text NOT NULL,
          payload       jsonb NOT NULL,
          traceparent   text NOT NULL,
          alert_event_id bigint REFERENCES alert_event(id),
          state         text NOT NULL DEFAULT 'pending'
                          CHECK (state IN ('pending','sent','failed','abandoned')),
          attempts      int NOT NULL DEFAULT 0,
          next_attempt_at timestamptz NOT NULL DEFAULT now(),
          last_error    text,
          created_at    timestamptz NOT NULL DEFAULT now(),
          sent_at       timestamptz
        )
    """)
    op.execute("CREATE INDEX ON outbox (state, next_attempt_at) WHERE state = 'pending'")


def downgrade() -> None:
    for table in ("outbox", "job"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
