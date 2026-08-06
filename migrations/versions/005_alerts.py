"""005_alerts — alert_rule · alert_state · alert_event。

docs/blocks/02-database.md §5。

三个不可动的点：

1. alert_rule 改动 = 插入新 version，旧 version 永久保留。is_current 的 partial
   unique index 保证同一 rule_key 只有一个生效版本。必须保留旧版本，因为
   alert_event.rule_version 要指向它——否则无法解释三个月前那次告警按什么阈值触发。
   这也是 eval 回放的前提。

2. alert_state.condition_met_since 是**时间戳不是计数器**。判定是
   now() - condition_met_since >= sustain_seconds，所以评估节奏（30s/60s/120s）
   是纯性能旋钮，改它不改变告警语义。如果发现改节奏改变了告警行为，那是 bug。

3. 组合级告警用 instrument_id IS NULL + UNIQUE NULLS NOT DISTINCT，不用哨兵行。
   哨兵行并没有消除分支，只是把分支从"告警查询"（约 5 处）搬到"标的查询"
   （十几处且会随功能增长）。需要 PG 15+，我们已定 PG 16/17。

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
    # spec 符合 schemas/alert_rule.v1.json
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

    # INSUFFICIENT_DATA 是吸收态而非错误态：进入时把原状态快照进
    # state_before_insufficient，恢复后回到原状态而非重置为 OK。
    # 否则 provider 抖一下就丢掉整个 PENDING 计时。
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

    # 审计表，三个消费者：报告的"本月触发 N 次"、UI 历史时间线、eval 回放。
    # 只有 alert_state（当前态）不够。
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
