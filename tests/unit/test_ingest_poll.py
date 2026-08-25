"""The pure decisions the poller makes: where to resume, and what a bar becomes."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.providers import alpaca, binance_rest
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


def test_the_venue_agnostic_day_is_the_utc_date_minus_one():
    """`settled_utc_day` is what is left of the old `yesterday()` after Unit 26b
    took the fetch bound away from it: the rule for callers that have no exchange
    to ask about, which is the job stamp and the two portfolio `as_of` defaults."""
    just_after_midnight = datetime(2026, 8, 18, 0, 0, 3, tzinfo=UTC)
    assert ingest_poll.settled_utc_day(just_after_midnight) == END


def test_the_fetch_bound_is_the_venues_own_last_close():
    """The bound the poller actually uses, and the reason it is not one value.

    Same instant, two venues, two answers. Monday 00:00 UTC: Binance has closed
    Sunday like every other day, while the US tape's last close was Friday's --
    so a single bound either asks Alpaca for two days that do not exist or stops
    Binance a day short. This is the request-shape half of the change; no bar
    moves, because a provider asked about a shut day returns nothing either way.
    """
    monday_midnight = datetime(2026, 8, 17, 0, 0, tzinfo=UTC)
    assert ingest_poll._fetch_bound("CRYPTO", monday_midnight) == date(2026, 8, 16)
    assert ingest_poll._fetch_bound("XNAS", monday_midnight) == date(2026, 8, 14)


def test_the_fetch_bound_never_reaches_into_a_running_session():
    """The invariant the whole rule exists for. 18:00Z is inside the US summer
    session, so today's candle is partial and today must not be asked for; 21:00Z
    is after the close, and the same rule now lets today through on its own --
    which the UTC stand-in could not have done at any hour."""
    mid_session = datetime(2026, 8, 19, 18, 0, tzinfo=UTC)
    after_close = datetime(2026, 8, 19, 21, 0, tzinfo=UTC)
    assert ingest_poll._fetch_bound("XNAS", mid_session) == date(2026, 8, 18)
    assert ingest_poll._fetch_bound("XNAS", after_close) == date(2026, 8, 19)


def test_an_uncovered_venue_falls_back_rather_than_stopping_the_poll():
    """XSHE keys both staleness tables and has no captured calendar. A missing
    calendar must not mean a missing bar: the fallback is the same D-1 UTC bound
    the whole poller used before, which has never written a wrong row -- only
    asked about days that have none."""
    monday_midnight = datetime(2026, 8, 17, 0, 0, tzinfo=UTC)
    assert ingest_poll._fetch_bound("XSHE", monday_midnight) == date(2026, 8, 16)
    assert ingest_poll._fetch_bound("XSHE", monday_midnight) == ingest_poll.settled_utc_day(
        monday_midnight
    )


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


# -- the FX window, which is not the bar window --------------------------------


def test_fx_asks_through_today_and_bars_through_yesterday():
    """The two day rules must not be merged, and this is the assertion that says so.

    A daily bar for today does not exist until the session closes. A daily reference
    rate for today is published mid-session and is final when it appears -- measured:
    at 14:58 UTC on 2026-08-18 Frankfurter answered `{"date":"2026-08-18"}` while
    `fx_rate`'s newest row was 2026-08-17, so the old shared rule was refusing a
    published rate and valuing every foreign holding one publication late.
    """
    from datetime import UTC, datetime

    now = datetime(2026, 8, 18, 14, 58, tzinfo=UTC)
    assert ingest_poll.fx_through(now) == date(2026, 8, 18)
    assert ingest_poll.settled_utc_day(now) == date(2026, 8, 17)
    assert ingest_poll.fx_through(now) != ingest_poll.settled_utc_day(now)
    # And not the bar poller's rule either, which is the third value in play.
    assert ingest_poll.fx_through(now) != ingest_poll._fetch_bound("XNAS", now)


def test_a_rate_for_a_settled_day_is_stamped_end_of_that_day():
    """The behaviour that was already right and must not regress: a past date's rate
    has no publication time from this provider, and end-of-day is the honest reading."""
    from datetime import UTC, datetime

    now = datetime(2026, 8, 18, 15, 20, tzinfo=UTC)
    assert ingest_poll.rate_observed_at(date(2026, 8, 17), now) == datetime(
        2026, 8, 17, 23, 59, 59, tzinfo=UTC
    )


def test_todays_rate_is_never_stamped_in_the_future():
    """The bug that only appeared once today entered the window.

    `bar_end_of_day` would stamp a rate fetched at 15:20 with an `as_of` of 23:59:59
    **today** -- a timestamp that has not happened. ARCHITECTURE's rule is that a
    price record carries the `as_of` the provider gave; Frankfurter gives a date and
    no time, so clamping to now is the strongest true claim available.
    """
    from datetime import UTC, datetime

    now = datetime(2026, 8, 18, 15, 20, tzinfo=UTC)
    stamped = ingest_poll.rate_observed_at(date(2026, 8, 18), now)
    assert stamped == now
    assert stamped <= now, "an as_of in the future is a claim about an unobserved rate"
    # And the boring half: the clamp must not drag a settled date forward to now.
    assert ingest_poll.rate_observed_at(date(2026, 8, 17), now) < now


def test_every_registered_bar_source_can_be_asked_for_its_headers():
    """A fetcher without a header rule would raise on the first poll of its source."""
    for src in ingest_poll.BAR_FETCHERS:
        assert ingest_poll.source_headers(src) is not None or src == alpaca.NAME


def test_a_keyless_source_asks_for_no_headers():
    assert ingest_poll.source_headers(binance_rest.NAME) == {}


def test_alpaca_without_a_credential_is_a_skip_and_not_an_empty_header_set(monkeypatch):
    """`None` and `{}` are two different answers, which is this project's oldest rule.

    An empty header set would send an unauthenticated request and get a 403 -- reported as
    a provider failure, which sends whoever reads the log to check the key's *validity*
    rather than its presence. `None` means "not configured", and the poller turns that into
    a named skip.
    """
    settings = ingest_poll.get_settings()
    monkeypatch.setattr(settings, "alpaca_key_id", "", raising=False)
    monkeypatch.setattr(settings, "alpaca_secret_key", "", raising=False)
    assert ingest_poll.source_headers(alpaca.NAME) is None

    monkeypatch.setattr(settings, "alpaca_key_id", "id", raising=False)
    monkeypatch.setattr(settings, "alpaca_secret_key", "secret", raising=False)
    assert ingest_poll.source_headers(alpaca.NAME) == {
        "APCA-API-KEY-ID": "id",
        "APCA-API-SECRET-KEY": "secret",
    }


def test_a_half_configured_credential_is_also_a_skip(monkeypatch):
    """One of the two set is a typo, not a configuration."""
    settings = ingest_poll.get_settings()
    monkeypatch.setattr(settings, "alpaca_key_id", "id", raising=False)
    monkeypatch.setattr(settings, "alpaca_secret_key", "", raising=False)
    assert ingest_poll.source_headers(alpaca.NAME) is None


def test_a_poll_that_wrote_nothing_and_failed_refuses_to_report_success():
    """The rule the missing 2026-08-24 equity session was hiding behind.

    Alpaca refused all six symbols, `_poll_one_source` swallowed the raises into
    `failures`, the handler logged and returned, and the job row said `state='done'`
    with an empty `last_error`. Nothing anywhere in the system disagreed with that.
    """
    result = ingest_poll.PollResult(written=0, failures=["alpaca:AAPL: HTTP 403"])
    with pytest.raises(ingest_poll.PollWroteNothing, match="daily bars"):
        result.raise_if_nothing_landed("daily bars")


def test_a_partly_successful_poll_still_succeeds():
    """The reason this is not `if not self.ok`.

    Retrying the whole run would re-fetch the half that worked, and the bars that did
    arrive are not improved by discarding them. The failures are recorded on the job row
    by the caller; they do not fail the job.
    """
    result = ingest_poll.PollResult(written=42, failures=["binance_rest:ETHUSDT: timeout"])
    result.raise_if_nothing_landed("daily bars")


def test_an_empty_window_with_no_failures_is_not_an_error():
    """A day the venue was shut, and a source skipped for a missing credential.

    Both write nothing and both are correct. Folding them in with the refusal above would
    make a weekend run go dead after five attempts, and would make running without an
    Alpaca key -- which `.env.example` states is supported -- a nightly failure.
    """
    ingest_poll.PollResult(written=0).raise_if_nothing_landed("daily bars")
    ingest_poll.PollResult(
        written=0, skipped=["alpaca: no credential configured"]
    ).raise_if_nothing_landed("daily bars")


def test_both_poll_handlers_act_on_the_outcome_rather_than_only_logging_it():
    """The same defect lived in two files, so the guard has to name both.

    `daily_fx` was byte-for-byte the same shape as `daily_bars` and would have been the
    second place to find this. Asserting on the source is crude, but the alternative is
    two integration tests standing up a provider each to prove that a call is made.

    Read through `ast` rather than by substring, and that is the whole point of this
    version. Both handlers name `raise_if_nothing_landed` in their own docstrings -- so
    a substring assertion passed off the prose, and deleting the call it exists to
    require left it green. A docstring is a `Constant` and never an `Attribute`, so the
    parsed form cannot see it, and the two facts the test wants are separate: two names
    must be *called*, and `log.warning` is only ever *referenced* -- it is assigned to
    `emit` rather than invoked, which a call-only walk would miss in the other direction.
    """
    import ast
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "app/services/jobs/handlers"
    for name in ("daily_bars.py", "daily_fx.py"):
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        attributes = [node for node in ast.walk(tree) if isinstance(node, ast.Attribute)]
        called = {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        referenced = {
            f"{node.value.id}.{node.attr}"
            for node in attributes
            if isinstance(node.value, ast.Name)
        }
        assert "raise_if_nothing_landed" in called, f"{name}: named but never called"
        assert "note_partial_failure" in called, f"{name}: named but never called"
        assert "log.warning" in referenced, f"{name}: a survived failure must not log as INFO"
