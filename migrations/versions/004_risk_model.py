"""004_risk_model -- vol_estimate.

Design doc: Block 02 section 4.

converged, fallback_from and n_obs are how two degradation rules become
observable: "GARCH did not converge, fall back to EWMA" and "fewer than 250
days of history, fall back to EWMA". Without these three columns the model
degrades silently and you never find out -- and the drawdown-diagnosis skill's
fourth step depends on them.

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
