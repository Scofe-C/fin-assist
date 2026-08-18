"""The pure decisions the poller makes: where to resume, and what a bar becomes."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from app.providers.base import RAW, ProviderBar
from app.services import ingest_poll
from app.store.bars import LatestClose

END = date(2026, 8, 17)


def stored(day: date) -> LatestClose:
    return LatestClose(
        bar_date=day,
        close=Decimal("100"),
        as_of=datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=UTC),
    )


def test_yesterday_is_the_utc_date_minus_one():
    """The whole reason today is never written: daily_bucket fires at 00:00 UTC,
    which is 20:00 ET -- twenty-one hours before the US close."""
    just_after_midnight = datetime(2026, 8, 18, 0, 0, 3, tzinfo=UTC)
    assert ingest_poll.yesterday(just_after_midnight) == END


def test_a_fresh_instrument_gets_a_bounded_catch_up_not_a_backfill():
    assert ingest_poll._resume_from(None, END, 7) == date(2026, 8, 10)


def test_resume_is_the_day_after_the_last_stored_bar():
    assert ingest_poll._resume_from(stored(date(2026, 8, 15)), END, 7) == date(2026, 8, 16)


def test_a_long_gap_is_floored_rather_than_backfilled():
    """An instrument last seen in March must not silently pull five months on a
    nightly run. That is what scripts/backfill_daily_bars.py is for."""
    assert ingest_poll._resume_from(stored(date(2026, 3, 1)), END, 7) == date(2026, 8, 10)


def test_nothing_to_do_reads_as_a_start_past_the_end():
    """Yesterday already stored: start becomes today, which the caller skips.
    This is why a second run of the nightly job writes nothing at all."""
    assert ingest_poll._resume_from(stored(END), END, 7) > END


def test_a_provider_bar_keeps_its_own_as_of_and_adjust_kind():
    bar = ProviderBar(
        provider_symbol="BTCUSDT",
        bar_date=END,
        open=Decimal("1"),
        high=Decimal("2"),
        low=Decimal("0.5"),
        close=Decimal("1.5"),
        volume=None,
        as_of=datetime(2026, 8, 17, 23, 59, 59, 999000, tzinfo=UTC),
        adjust_kind=RAW,
    )
    row = ingest_poll.bars_to_rows([bar], 7, "binance_rest")[0]

    assert (row.instrument_id, row.src) == (7, "binance_rest")
    assert row.as_of == bar.as_of, "the provider's close time, never ours"
    assert row.adjust_kind == RAW
    assert row.volume is None, "an absent volume stays absent rather than becoming 0"
