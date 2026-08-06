"""010_broker -- broker_snapshot, reconciliation (v1.5).

Design doc: Block 02 section 11. DDL only.

Reconciliation never overwrites txn. A difference is resolved by inserting a
new txn, with resolved_by_txn_id recording the link. Append-only holds.

diff_class='cost_basis_method' defaults to status='accepted': we use average
cost, US brokers default to FIFO, so cost basis will differ systematically.
That is not a bug, it is a definitional difference, so it is auto-classified as
known-and-acceptable and does not bother the user. Every other class needs a
decision.

broker_value and computed_value use bare numeric(38,18) rather than the qty
DOMAIN because one column holds both quantities and cost bases (field decides
which) -- same precision requirement, different semantics. This follows the
design doc as written.

Revision ID: 010_broker
Revises: 009_news
"""

from __future__ import annotations

from alembic import op

revision = "010_broker"
down_revision = "009_news"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE broker_snapshot (
          id            bigserial PRIMARY KEY,
          user_id       int  NOT NULL REFERENCES app_user(id),
          src           text NOT NULL,
          as_of         timestamptz NOT NULL,
          raw           jsonb NOT NULL,
          created_at    timestamptz NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE reconciliation (
          id            bigserial PRIMARY KEY,
          snapshot_id   bigint NOT NULL REFERENCES broker_snapshot(id),
          instrument_id int    NOT NULL REFERENCES instrument(id),
          field         text   NOT NULL CHECK (field IN ('quantity','cost_basis')),
          broker_value  numeric(38,18),
          computed_value numeric(38,18),
          diff_class    text NOT NULL CHECK (diff_class IN
                          ('cost_basis_method','missing_txn','extra_txn','rounding','unknown')),
          status        text NOT NULL DEFAULT 'open'
                          CHECK (status IN ('open','accepted','resolved')),
          resolved_by_txn_id bigint REFERENCES txn(id),
          created_at    timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade() -> None:
    for table in ("reconciliation", "broker_snapshot"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
