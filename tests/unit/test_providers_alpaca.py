"""The Alpaca decoder and pager, driven by captured responses.

Four recordings, and the pair is the point: the same six sessions across AAPL's 4:1
split, requested `raw` and `all`. They differ in exactly one request parameter, which is
what makes them evidence rather than illustration -- the lesson the Gemini two-step
capture paid for, where a pair recorded in two runs differed in two things and
demonstrated nothing.

Everything here is pure except the pager, which runs against a stub client.
"""

from __future__ import annotations

import json
import pathlib
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.domain.types import BACK, RAW
from app.providers import alpaca
from app.providers.base import MalformedFrameError, ProviderPagingError
from tests.provider_fixtures import FIXTURE_ROOT, load_rest

RECENT = load_rest("alpaca", "bars_aapl_recent")
SPLIT_RAW = load_rest("alpaca", "bars_aapl_split_raw")
SPLIT_ALL = load_rest("alpaca", "bars_aapl_split_all")
SIP = load_rest("alpaca", "bars_sip_forbidden")

SPLIT_DAY = date(2020, 8, 31)


def decode(recording: Any, adjustment: str) -> list:
    bars, _ = alpaca.decode_bars("AAPL", adjustment, recording.payload)
    return bars


def test_the_fixtures_are_captured_not_hand_written():
    for recording in (RECENT, SPLIT_RAW, SPLIT_ALL):
        assert recording.status == 200
        assert recording.header["captured_at"]
        assert "data.alpaca.markets" in recording.header["url"]


def test_the_recent_window_is_recorded_on_the_feed_that_answers_for_today():
    """It reaches into today, so it cannot be the consolidated tape."""
    assert RECENT.header["params"]["feed"] == alpaca.FEED_IEX


def test_every_captured_bar_decodes_in_order():
    bars = decode(RECENT, "raw")
    assert len(bars) >= 2
    dates = [bar.bar_date for bar in bars]
    assert dates == sorted(dates)
    assert len(set(dates)) == len(dates), "one bar per session"
    for bar in bars:
        assert bar.provider_symbol == "AAPL"
        assert bar.low <= bar.open <= bar.high
        assert bar.low <= bar.close <= bar.high
        assert bar.adjust_kind == RAW


def test_no_price_is_ever_a_float():
    """The `.json()` defect, asserted where it could actually happen.

    Binance quotes prices as strings, so its decoder could never fail this way. Alpaca
    quotes them as JSON **numbers** -- `"c":195.66` -- so this is the provider where
    `parse_float=Decimal` is load-bearing rather than belt-and-braces.
    """
    for bar in decode(RECENT, "raw"):
        for value in (bar.open, bar.high, bar.low, bar.close, bar.volume):
            assert isinstance(value, Decimal), f"{value!r} is {type(value).__name__}"


def test_the_price_is_quoted_as_a_json_number_in_the_recording():
    """The premise of the test above, read off the file's own bytes.

    Not off `payload`: `load_rest` parses with `parse_float=Decimal`, which is the whole
    defence being asserted, so a check against the parsed object could not tell a JSON
    number from a JSON string. The raw text can.
    """
    text = (FIXTURE_ROOT / "alpaca" / "bars_aapl_split_raw.json").read_text(encoding="utf-8")
    # A pattern rather than a literal price: the recording is refreshed from a live
    # endpoint, and the tape's own close is not this test's business. What is its business
    # is the absence of quotation marks around it.
    assert re.search(r'"c": \d+\.\d+', text), "prices must be bare JSON numbers"
    assert not re.search(r'"c": "', text)


def test_as_of_is_the_session_start_the_provider_gave_and_not_a_made_up_close():
    """Alpaca sends no close time, so we do not invent one.

    04:00Z is midnight in New York on a summer session; the UTC date of that instant is
    the session date, which is why this decoder needs no trading calendar. A fabricated
    20:00Z would be our timestamp wearing the provider's clothes, and ARCHITECTURE's rule
    is that every price record carries the `as_of` the provider gave.
    """
    for bar in decode(SPLIT_RAW, "raw"):
        assert bar.as_of.tzinfo is not None
        assert bar.as_of.date() == bar.bar_date
        assert bar.as_of.hour in (4, 5), bar.as_of.isoformat()
        assert bar.as_of.minute == 0


def test_the_two_adjustments_disagree_across_the_split_by_a_factor_of_four():
    """Why `adjust_kind` is in the primary key, in one assertion.

    `raw` is the observed tape: 499.345 on the Friday and 129.11 on the Monday, which to
    anything computing returns is a -74% day. `all` is the re-adjusted series and is
    continuous across the same boundary. A history holding only `raw` would hand
    `risk_model` that fake crash.
    """
    raw = {bar.bar_date: bar.close for bar in decode(SPLIT_RAW, "raw")}
    back = {bar.bar_date: bar.close for bar in decode(SPLIT_ALL, "all")}

    before = date(2020, 8, 28)
    assert raw[before] > 400
    assert back[before] < 200
    # Four to one, within the dividend adjustment `all` also applies.
    ratio = raw[before] / back[before]
    assert Decimal("3.9") < ratio < Decimal("4.2"), ratio

    # And the adjusted series does not jump where the raw one does.
    raw_step = raw[SPLIT_DAY] / raw[before]
    back_step = back[SPLIT_DAY] / back[before]
    assert raw_step < Decimal("0.3")
    assert Decimal("0.9") < back_step < Decimal("1.1")


def test_the_pair_differs_in_exactly_one_request_parameter():
    """What makes the two files evidence rather than two illustrations."""
    raw_params = dict(SPLIT_RAW.header["params"])
    all_params = dict(SPLIT_ALL.header["params"])
    differing = {k for k in raw_params | all_params if raw_params.get(k) != all_params.get(k)}
    assert differing == {"adjustment"}
    assert SPLIT_RAW.header["url"] == SPLIT_ALL.header["url"]


def test_volume_is_identical_on_the_post_split_days_and_not_before():
    """The split rewrites prices and not share counts... after the split date.

    Alpaca's adjusted volume is scaled for sessions *before* the split -- 324,823 raw
    against 1,299,292 adjusted on the Wednesday -- and identical afterwards. Recorded
    because it is the opposite of what "prices are adjusted, volume is not" would suggest,
    and a reader summing volume across a split needs to know which series they are in.
    """
    raw = {bar.bar_date: bar.volume for bar in decode(SPLIT_RAW, "raw")}
    back = {bar.bar_date: bar.volume for bar in decode(SPLIT_ALL, "all")}

    assert raw[date(2020, 8, 26)] != back[date(2020, 8, 26)]
    assert raw[date(2020, 9, 1)] == back[date(2020, 9, 1)]


def test_the_adjustment_decides_the_adjust_kind():
    assert [bar.adjust_kind for bar in decode(SPLIT_RAW, "raw")] == [RAW] * 6
    assert [bar.adjust_kind for bar in decode(SPLIT_ALL, "all")] == [BACK] * 6


def test_an_unknown_adjustment_is_refused_rather_than_defaulted():
    """A third adjustment needs a third `adjust_kind` decided before it can be decoded."""
    with pytest.raises(ValueError, match="unknown adjustment"):
        alpaca.decode_bars("AAPL", "split", SPLIT_RAW.payload)


def test_the_consolidated_tape_is_refused_for_today_and_served_for_a_settled_window():
    """The distinction the whole feed choice rests on, read off two recordings.

    The first probe of `sip` was a 403 and the easy conclusion -- "this key is IEX only" --
    was wrong. The body says *recent*, and the same feed answers 200 for a window ending
    before today, which is the only window the bar poller ever asks for. Both halves are
    recorded, because a claim about a live endpoint asserted from one call is a belief.

    `get_json` maps 403 to ProviderAuthError and nothing catches it: a fallback to IEX
    would write two tapes under one `src` with nothing in the row saying which.
    """
    assert SIP.status == 403
    assert SIP.header["params"]["feed"] == alpaca.FEED
    assert "recent" in json.dumps(SIP.payload).lower()

    assert SPLIT_RAW.status == 200
    assert SPLIT_RAW.header["params"]["feed"] == alpaca.FEED
    # The settled window and the refused one differ in the dates and in nothing else.
    assert SPLIT_RAW.header["params"]["adjustment"] == SIP.header["params"]["adjustment"]


def test_the_feed_is_the_consolidated_tape_and_iex_is_not_a_fallback():
    """A named constant is not a code path. `FEED_IEX` exists for the capture script."""
    assert alpaca.FEED == "sip"
    assert alpaca.bar_params(date(2026, 8, 10), date(2026, 8, 11), "raw", None)["feed"] == "sip"
    source = (
        pathlib.Path(alpaca.__file__).read_text(encoding="utf-8").split('"""', 2)[2]
    )
    assert "FEED_IEX" not in source.split("def bar_params")[1], (
        "the IEX feed must not appear in any fetch path; a silent degrade would write "
        "two tapes under one src"
    )


def test_a_symbol_with_no_bars_is_not_an_error():
    """A holiday week, or an instrument that had not listed yet."""
    bars, token = alpaca.decode_bars("AAPL", "raw", {"bars": None, "next_page_token": None})
    assert bars == []
    assert token is None


def test_a_malformed_payload_names_what_was_wrong():
    with pytest.raises(MalformedFrameError, match="expected a bars object"):
        alpaca.decode_bars("AAPL", "raw", [1, 2, 3])
    with pytest.raises(MalformedFrameError, match="bars is str"):
        alpaca.decode_bars("AAPL", "raw", {"bars": "nope"})
    with pytest.raises(MalformedFrameError, match="not a timestamp string"):
        alpaca.decode_bars(
            "AAPL", "raw", {"bars": [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]}
        )
    with pytest.raises(MalformedFrameError, match="carries no offset"):
        alpaca.decode_bars(
            "AAPL",
            "raw",
            {"bars": [{"t": "2026-08-17T04:00:00", "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]},
        )


def test_the_end_parameter_covers_the_last_day_asked_for():
    """A bare date would be read as its midnight, which excludes that session."""
    params = alpaca.bar_params(date(2026, 8, 10), date(2026, 8, 14), "raw", None)
    assert params["start"] == "2026-08-10"
    assert params["end"].startswith("2026-08-14T23:59:59")
    assert params["feed"] == alpaca.FEED
    assert "page_token" not in params


def test_a_settled_day_asked_for_later_is_not_clamped():
    """The clamp must not reach the backfill, which is every window but the newest.

    `--years 3` asks for a window whose last instant is hours or years old, and moving
    that `end` would change what history a backfill writes. The guard is only about the
    newest edge, so a settled `end` has to come out byte-identical.
    """
    params = alpaca.bar_params(
        date(2023, 8, 17),
        date(2026, 8, 21),
        "raw",
        None,
        now=datetime(2026, 8, 25, 3, 43, tzinfo=UTC),
    )
    assert params["end"] == "2026-08-21T23:59:59.999999Z"


def test_the_nightly_windows_end_is_pulled_back_out_of_the_refused_zone():
    """The exact request that lost a trading day, and what the clamp does to it.

    2026-08-25T00:12:06Z, asking for a window ending 2026-08-24 -- an `end` twelve
    minutes old, inside the subscription's rolling refusal. Measured against the live
    endpoint that day: `end` two minutes old answered 403, twenty minutes old answered
    200 and carried the missing session.
    """
    now = datetime(2026, 8, 25, 0, 12, 6, tzinfo=UTC)
    params = alpaca.bar_params(date(2026, 8, 22), date(2026, 8, 24), "raw", None, now=now)

    sent = datetime.fromisoformat(params["end"].replace("Z", "+00:00"))
    assert sent < now, "an end inside the refused window is what produced the 403"
    assert now - sent == alpaca.SIP_RECENCY_MARGIN
    assert sent.date() == date(2026, 8, 24), (
        "the clamp must not fall out of the day being asked for, or it stops asking "
        "for the session it exists to fetch"
    )


def test_the_margin_clears_the_window_that_was_measured_refused():
    """A defence sized below the thing it defends against is not a defence.

    2 minutes was refused and 20 was served, so the tier's window sits between them.
    A margin at or under the refused end of that range restores the defect in full,
    and nothing else in the file would catch it.
    """
    assert alpaca.SIP_RECENCY_MARGIN > timedelta(minutes=15)


class StubClient:
    """A client whose pages are decided by the test, not by a server.

    Keyed on `page_token` rather than on the call count, because this provider is fetched
    **twice** per window -- once per adjustment -- so a counter would hand the second
    adjustment the first one's last page and quietly stop after one call.
    """

    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages
        self.calls: list[dict[str, Any]] = []

    async def get(self, url: str, params: dict[str, Any]) -> Any:
        self.calls.append(params)
        token = params.get("page_token")
        index = 0 if token is None else next(
            i for i, page in enumerate(self.pages) if page.get("next_page_token") == token
        ) + 1
        return StubResponse(self.pages[min(index, len(self.pages) - 1)])


class StubResponse:
    status_code = 200

    def __init__(self, page: dict[str, Any]) -> None:
        self.text = json.dumps(page)


def bar(day: date, close: Any = 100.5) -> dict[str, Any]:
    """A page row in the provider's own wire shape.

    The prices are float *literals* on purpose and there is no `float()` call here: this
    stub exists to reproduce the fact that Alpaca sends JSON numbers where Binance sends
    strings, which is the whole reason `load_frame` parses with `parse_float=Decimal`. A
    stub quoting its prices would test the easy provider twice.

    Annotated `Any` rather than `float` because `check_no_float_money` reads annotations as
    well as calls -- correctly: a `float` in a signature is how one gets into arithmetic.
    The gate caught this while it was `float`, which is the gate working.
    """
    opened = datetime(day.year, day.month, day.day, 4, tzinfo=UTC)
    return {
        "t": opened.isoformat().replace("+00:00", "Z"),
        "o": 99.5,
        "h": 101.5,
        "l": 98.5,
        "c": close,
        "v": 1000,
    }


@pytest.mark.asyncio
async def test_both_series_come_back_from_one_call():
    """The two adjustments are fetched together, deliberately.

    `ingest_poll` resumes from the newest stored **raw** bar, so a run that fetched one
    series and not the other would leave the adjusted history permanently short by exactly
    the days it had marked as done.
    """
    client = StubClient([{"bars": [bar(date(2026, 8, 10))], "next_page_token": None}])
    bars = await alpaca.fetch_daily_bars(client, "AAPL", date(2026, 8, 10), date(2026, 8, 10))

    assert sorted({b.adjust_kind for b in bars}) == [BACK, RAW]
    assert [call["adjustment"] for call in client.calls] == ["all", "raw"]


@pytest.mark.asyncio
async def test_paging_follows_the_token_and_stops_when_it_is_absent():
    client = StubClient(
        [
            {"bars": [bar(date(2026, 8, 10))], "next_page_token": "second"},
            {"bars": [bar(date(2026, 8, 11))], "next_page_token": None},
        ]
    )
    bars = await alpaca.fetch_daily_bars(client, "AAPL", date(2026, 8, 10), date(2026, 8, 11))

    # Two pages per adjustment, two adjustments.
    assert len(client.calls) == 4
    assert client.calls[1]["page_token"] == "second"
    assert len(bars) == 4


@pytest.mark.asyncio
async def test_a_provider_that_keeps_handing_back_a_token_is_bounded():
    """The failure this prevents is an unbounded loop inside a job holding a transaction."""
    client = StubClient([{"bars": [bar(date(2026, 8, 10))], "next_page_token": "again"}])
    with pytest.raises(ProviderPagingError, match="more than 2 pages"):
        await alpaca.fetch_daily_bars(
            client, "AAPL", date(2026, 8, 10), date(2026, 8, 11), max_pages=2
        )


@pytest.mark.asyncio
async def test_a_bar_outside_the_window_is_dropped():
    """The request bounds the window and this asserts it, because a bar past the end
    would silently extend a history whose reach the caller believes it knows."""
    client = StubClient(
        [{"bars": [bar(date(2026, 8, 9)), bar(date(2026, 8, 20))], "next_page_token": None}]
    )
    bars = await alpaca.fetch_daily_bars(client, "AAPL", date(2026, 8, 10), date(2026, 8, 11))
    assert bars == []


@pytest.mark.asyncio
async def test_an_inverted_window_is_refused_before_any_call():
    client = StubClient([{"bars": [], "next_page_token": None}])
    with pytest.raises(ValueError, match="is before start"):
        await alpaca.fetch_daily_bars(client, "AAPL", date(2026, 8, 11), date(2026, 8, 10))
    assert client.calls == []


def test_the_auth_headers_are_the_two_the_provider_documents():
    assert alpaca.auth_headers("id", "secret") == {
        "APCA-API-KEY-ID": "id",
        "APCA-API-SECRET-KEY": "secret",
    }
