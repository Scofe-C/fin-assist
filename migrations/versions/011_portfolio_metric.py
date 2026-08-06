"""011_portfolio_metric — portfolio_metric（Block 07）。

docs/blocks/02-database.md §4b。DDL only。

⚠️ value 可为 NULL，配 n_obs。历史不足 60 日时相关性无意义，
写 NULL 比用 12 个点算出一个数好——后者会静默产生假信号。
NULL ≠ 0 是 CLAUDE.md 那条"缺失与零永不共用一个表示"的第二个实例
（第一个是告警的 INSUFFICIENT_DATA ≠ OK）。

metric 取值：avg_pairwise_corr · hhi · top1_weight · portfolio_sigma_ann ·
beta_vs_benchmark · var95_1d · es95_1d · benchmark_sigma_percentile。
取值集合刻意不下 CHECK：Block 07 还会增删，下了 CHECK 每次增删都要一个 migration。
（约束在应用层，且 07 的 metric_threshold 规则参数与它绑定。）

Revision ID: 011_portfolio_metric
Revises: 010_broker
"""

from __future__ import annotations

from alembic import op

revision = "011_portfolio_metric"
down_revision = "010_broker"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE portfolio_metric (
          user_id     int  NOT NULL REFERENCES app_user(id),
          metric_date date NOT NULL,
          metric      text NOT NULL,
          value       ratio,
          window_days int,
          n_obs       int,
          computed_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (user_id, metric_date, metric)
        )
    """)
    op.execute("CREATE INDEX ON portfolio_metric (user_id, metric, metric_date DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS portfolio_metric CASCADE")
