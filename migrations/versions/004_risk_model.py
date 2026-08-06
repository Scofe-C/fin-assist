"""004_risk_model — vol_estimate。

docs/blocks/02-database.md §4。

converged / fallback_from / n_obs 三列是两条降级规则的落地：
"GARCH 不收敛 → 退 EWMA" 与 "历史不足 250 日 → 退 EWMA"。
没有这三列，模型静默降级你永远不知道。

Revision ID: 004_risk_model
Revises: 003_timeseries
"""

from __future__ import annotations

from alembic import op

revision = "004_risk_model"
down_revision = "003_timeseries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE vol_estimate (
          instrument_id int  NOT NULL REFERENCES instrument(id),
          est_date      date NOT NULL,
          estimator     text NOT NULL CHECK (estimator IN ('ewma','garch11')),
          sigma_daily   ratio NOT NULL,
          model_version text NOT NULL,
          converged     boolean NOT NULL,
          fallback_from text,
          n_obs         int NOT NULL,
          computed_at   timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (instrument_id, est_date, estimator)
        )
    """)
    op.execute("CREATE INDEX ON vol_estimate (instrument_id, est_date DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vol_estimate CASCADE")
