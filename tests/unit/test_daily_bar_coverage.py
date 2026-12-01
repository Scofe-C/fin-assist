"""A three-year daily backfill lands in partitions the migrations made, on any day.

Pure arithmetic over the migrations' own constants, so it holds every day of the year
rather than only on the day CI happens to run -- the contract test beside the real
table can only fail on the 1st of a month.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from app.providers.binance_rest import days_back
from app.services.ingest_poll import settled_utc_day
from app.store.partitions import add_months, month_start

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
FIRST_DAY = date(2024, 1, 1)
DAYS = 4 * 366


def _back_months(filename: str) -> int:
    spec = importlib.util.spec_from_file_location(filename, VERSIONS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DAILY_BACK_MONTHS


def _days_the_backfill_starts_uncovered(back_months: int) -> list[date]:
    """Migration days on which `backfill_daily_bars.py --years 3` starts before coverage."""
    missed = []
    for offset in range(DAYS):
        migrated = FIRST_DAY + timedelta(days=offset)
        covered_from = add_months(migrated, -back_months)
        now = datetime(migrated.year, migrated.month, migrated.day, 12, tzinfo=UTC)
        if month_start(days_back(settled_utc_day(now), 3)) < covered_from:
            missed.append(migrated)
    return missed


def test_with_032_every_migration_day_covers_the_backfill() -> None:
    back = max(_back_months("003_timeseries.py"), _back_months("032_daily_bar_back_margin.py"))
    assert _days_the_backfill_starts_uncovered(back) == []


def test_003_alone_misses_early_in_a_month() -> None:
    """The control: without it the test above would pass for a wrong reason.

    The 2nd misses when 1096 days is a day more than the three calendar years before.
    """
    missed = _days_the_backfill_starts_uncovered(_back_months("003_timeseries.py"))
    assert missed, "003 alone covers every day, so 032 is not needed"
    assert {day.day for day in missed} == {1, 2}
