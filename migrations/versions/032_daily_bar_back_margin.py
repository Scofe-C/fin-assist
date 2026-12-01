"""032_daily_bar_back_margin -- one more month of daily_bar partitions, backwards.

Migration 003 counts 36 months back from the day it runs; a three-year backfill
starts 1096 days before yesterday. Migrated on the 1st of a month, or on the 2nd when
those three years hold no 29 February, the backfill's first month is 37 back and has no
partition. 37 covers every day: `tests/unit/test_daily_bar_coverage.py`, four years.

`IF NOT EXISTS`, so a database migrated long ago, whose coverage already reaches
further back, gets nothing new.

Downgrade is a no-op: on such a database this month predates 032 and may hold bars.

Revision ID: 032_daily_bar_back_margin
Revises: 031_fx_rate_src_key
"""

from __future__ import annotations

from datetime import UTC, datetime

from alembic import op

from app.store.partitions import add_months, create_partition_sql

revision = "032_daily_bar_back_margin"
down_revision = "031_fx_rate_src_key"
branch_labels = None
depends_on = None

DAILY_BACK_MONTHS = 37


def upgrade() -> None:
    today = datetime.now(UTC).date()
    op.execute(create_partition_sql("daily_bar", add_months(today, -DAILY_BACK_MONTHS)))


def downgrade() -> None:
    pass
