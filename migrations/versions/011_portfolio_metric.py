"""011_portfolio_metric -- portfolio_metric (Block 07).

Design doc: Block 02 section 4b. DDL only.

value is nullable and paired with n_obs. With fewer than 60 days of history a
correlation is meaningless, and writing NULL is better than computing a number
from 12 points -- the latter silently manufactures a false signal. NULL is not
0. This is the second instance of the "absent and zero never share a
representation" convention; the first is INSUFFICIENT_DATA not being OK.

metric values: avg_pairwise_corr, hhi, top1_weight, portfolio_sigma_ann,
beta_vs_benchmark, var95_1d, es95_1d, benchmark_sigma_percentile. The set
deliberately carries no CHECK constraint: Block 07 will still be adding and
removing metrics, and a CHECK would make each change require a migration. The
constraint lives in the application layer, alongside the metric_threshold rule
parameter it is coupled to.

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
