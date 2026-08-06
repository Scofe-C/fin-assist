"""010_broker — broker_snapshot · reconciliation（v1.5）。

docs/blocks/02-database.md §11。DDL only。

对账永不覆盖 txn。差异通过插入新 txn 解决，resolved_by_txn_id 留痕，
append-only 不破。

diff_class='cost_basis_method' 默认 status='accepted'：我们用平均成本法，
美国券商默认 FIFO，成本基准会系统性不一致。这不是 bug 是口径差异。

broker_value / computed_value 用裸 numeric(38,18) 而非 qty DOMAIN，
因为同一列既装数量也装成本基准（field 决定语义），两者精度诉求相同但语义不同。
这是文档原文的选择，照抄。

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
