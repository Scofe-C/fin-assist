"""003_timeseries -- daily_bar, minute_bar (partitioned), fx_rate.

Design doc: Block 02 sections 3 and 13.

adjust_kind is part of the primary key, which physically separates raw (used
for valuation) from back (used for returns, technical indicators and GARCH).

minute_bar.high is the column the alert sustain check reads. Reading only
last_price cannot see an intra-minute recovery -- a price that breaks the
threshold at T+0, recovers at T+30 and breaks again at T+60 would be
misjudged as "never recovered for 60 seconds". What "sustained" actually means
is that the window's high is still below the threshold.

Partition ranges (decided here; the design doc only said "monthly, pre-create
three months ahead"):
  daily_bar   36 months back -- GARCH needs 2-3 years of history and a backfill
              should not land entirely in DEFAULT
  minute_bar  1 month back -- retention is only 90 days
Both go three months forward, after which Unit 2's monthly ensure_partitions
job takes over.

The DEFAULT partition is the backstop. Without it an insert outside the
pre-created range errors outright. A DEFAULT partition with rows in it means
pre-creation failed, which is an ops alert (Unit 2's /metrics).

Revision ID: 003_timeseries
Revises: 002_ledger
"""

from __future__ import annotations

from datetime import UTC, datetime

from alembic import op

from app.store.partitions import (
    add_months,
    create_default_partition_sql,
    create_partition_sql,
    default_partition_name,
    months_between,
    partition_name,
)

revision = "003_timeseries"
down_revision = "002_ledger"
branch_labels = None
depends_on = None

DAILY_BACK_MONTHS = 36
MINUTE_BACK_MONTHS = 1
FORWARD_MONTHS = 3


def _span(back_months: int) -> tuple:
    today = datetime.now(UTC).date()
    return add_months(today, -back_months), add_months(today, FORWARD_MONTHS + 1)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE daily_bar (
          instrument_id int  NOT NULL REFERENCES instrument(id),
          bar_date      date NOT NULL,
          adjust_kind   text NOT NULL CHECK (adjust_kind IN ('raw','back')),
          open px, high px, low px, close px NOT NULL,
          volume        qty,
          src           text NOT NULL,
          as_of         timestamptz NOT NULL,
          PRIMARY KEY (instrument_id, bar_date, adjust_kind)
        ) PARTITION BY RANGE (bar_date)
    """)

    op.execute("""
        CREATE TABLE minute_bar (
          instrument_id int NOT NULL REFERENCES instrument(id),
          bucket        timestamptz NOT NULL,
          open px, high px, low px, close px NOT NULL,
          volume        qty,
          tick_count    int NOT NULL,
          src           text NOT NULL,
          PRIMARY KEY (instrument_id, bucket)
        ) PARTITION BY RANGE (bucket)
    """)

    for table, back in (("daily_bar", DAILY_BACK_MONTHS), ("minute_bar", MINUTE_BACK_MONTHS)):
        start, end = _span(back)
        for month in months_between(start, end):
            op.execute(create_partition_sql(table, month))
        op.execute(create_default_partition_sql(table))

    op.execute("CREATE INDEX ON daily_bar  (instrument_id, bar_date DESC)")
    op.execute("CREATE INDEX ON minute_bar (instrument_id, bucket DESC)")

    # fx_rate stores as_of and src so historical conversions in reports are
    # reproducible.
    op.execute("""
        CREATE TABLE fx_rate (
          base  currency_code NOT NULL,
          quote currency_code NOT NULL,
          rate_date date NOT NULL,
          rate  ratio NOT NULL,
          src   text NOT NULL,
          as_of timestamptz NOT NULL,
          PRIMARY KEY (base, quote, rate_date)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS fx_rate CASCADE")
    for table, back in (("daily_bar", DAILY_BACK_MONTHS), ("minute_bar", MINUTE_BACK_MONTHS)):
        start, end = _span(back)
        for month in months_between(start, end):
            op.execute(f"DROP TABLE IF EXISTS {partition_name(table, month)} CASCADE")
        op.execute(f"DROP TABLE IF EXISTS {default_partition_name(table)} CASCADE")
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
