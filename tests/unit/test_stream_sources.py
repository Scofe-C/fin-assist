"""Tick sources: replay parsing, the two replay modes, and source construction."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

import pytest

from app import settings as settings_module
from app.domain.ticks import NO_SEQ
from app.services.stream_sources import (
    MAX_GAP_MS,
    MalformedTickRecordError,
    NullTickSource,
    ReplayTickSource,
    build_source,
    load_records,
    parse_record,
)
from app.settings import MissingSecretError

REPO_ROOT = Path(__file__).resolve().parents[2]
DEV_FIXTURE = REPO_ROOT / "fixtures" / "ticks" / "dev.jsonl"

T0 = datetime(2026, 8, 5, 14, 23, 0, tzinfo=UTC)


def write(tmp_path: Path, lines: list[str], name: str = "t.jsonl") -> Path:
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def record(**overrides) -> str:
    base = {
        "instrument_id": 1,
        "src": "replay",
        "as_of": "2026-08-05T14:23:00+00:00",
        "price": "10.00",
    }
    base.update(overrides)
    return json.dumps(base)


# -- parsing ------------------------------------------------------------------


def test_price_is_parsed_from_the_recorded_digits():
    tick = parse_record(json.loads(record(price="61250.10")))
    assert tick.price == Decimal("61250.10")


def test_missing_seq_becomes_the_sentinel_not_zero():
    """Zero is a legitimate sequence number; absent is not the same thing."""
    assert parse_record(json.loads(record())).seq == NO_SEQ
    assert parse_record(json.loads(record(seq=0))).seq == 0


def test_missing_volume_stays_none():
    assert parse_record(json.loads(record())).volume is None


@pytest.mark.parametrize(
    "bad",
    [
        record(price="0"),
        record(price="abc"),
        record(as_of="not-a-date"),
        record(as_of="2026-08-05T14:23:00"),  # naive
        '{"src": "replay", "price": "1", "as_of": "2026-08-05T14:23:00+00:00"}',
    ],
    ids=["zero price", "unparseable price", "bad date", "naive date", "no instrument"],
)
def test_malformed_records_are_rejected(bad: str):
    with pytest.raises(MalformedTickRecordError):
        parse_record(json.loads(bad))


def test_a_bad_line_names_the_file_and_line_number(tmp_path: Path):
    """Failing at load with a location beats failing mid-replay without one."""
    path = write(tmp_path, [record(), record(price="0"), record()])
    with pytest.raises(MalformedTickRecordError) as exc:
        load_records(path)
    assert ":2:" in str(exc.value)


def test_comments_and_blank_lines_are_skipped(tmp_path: Path):
    path = write(tmp_path, ["# header", "", record(), "  ", record()])
    assert len(load_records(path)) == 2


def test_an_empty_file_is_an_error_not_an_empty_stream(tmp_path: Path):
    path = write(tmp_path, ["# only a comment"])
    with pytest.raises(MalformedTickRecordError):
        load_records(path)


def test_file_order_is_preserved_even_when_out_of_order(tmp_path: Path):
    """Sorting would launder the exact defect the CAS exists to survive."""
    path = write(
        tmp_path,
        [
            record(as_of="2026-08-05T14:23:12+00:00", price="2"),
            record(as_of="2026-08-05T14:23:11+00:00", price="1"),
        ],
    )
    assert [t.price for t in load_records(path)] == [Decimal("2"), Decimal("1")]


# -- the shipped fixture ------------------------------------------------------


def test_the_dev_fixture_parses():
    """It is loaded by the streamer at startup in compose; a typo is a crash."""
    assert len(load_records(DEV_FIXTURE)) == 72


def test_the_dev_fixture_covers_every_held_instrument():
    """The point of the file: the offline stack prices the whole demo portfolio.

    A count alone would not say that. `fixtures/portfolio/demo_txns.jsonl` holds
    these ten instruments (8, SPY, is a benchmark nobody holds), and a holding with
    no tick reads `missing` on the board -- which is a real state, but not one a
    default dev stack should be stuck in.
    """
    ticks = load_records(DEV_FIXTURE)
    assert {tick.instrument_id for tick in ticks} == {1, 2, 3, 4, 5, 6, 7, 9, 10, 11}


def test_the_dev_fixture_still_contains_its_two_rejection_cases():
    """The file's value is those two records; a tidy-up would silently remove them."""
    ticks = load_records(DEV_FIXTURE)
    duplicates = sum(
        1
        for a, b in zip(ticks, ticks[1:], strict=False)
        if (a.instrument_id, a.as_of, a.seq) == (b.instrument_id, b.as_of, b.seq)
    )
    backwards = sum(
        1
        for a, b in zip(ticks, ticks[1:], strict=False)
        if a.instrument_id == b.instrument_id and b.as_of < a.as_of
    )
    assert duplicates == 1
    assert backwards == 1


# -- modes --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_once_mode_keeps_recorded_timestamps_and_stops(tmp_path: Path):
    path = write(tmp_path, [record(as_of="2026-08-05T14:23:00+00:00")])
    source = ReplayTickSource(path, mode="once")
    assert source.expects_continuous_ticks is False
    assert source.reconnects is False
    ticks = [t async for t in source]
    assert [t.as_of for t in ticks] == [T0]


@pytest.mark.asyncio
async def test_live_mode_rebases_onto_now(tmp_path: Path):
    """Otherwise every replayed tick is stale on arrival and nothing evaluates."""
    path = write(
        tmp_path,
        [
            record(as_of="2026-08-05T14:23:00+00:00"),
            record(as_of="2026-08-05T14:23:30+00:00"),
        ],
    )
    started = datetime(2030, 1, 1, tzinfo=UTC)
    slept: list[int] = []

    async def sleeper(millis: int) -> None:
        slept.append(millis)

    source = ReplayTickSource(path, mode="live", sleeper=sleeper, now=lambda: started)
    assert source.expects_continuous_ticks is True
    # Continuous, but a file is not a connection: `live` loops internally and
    # never returns, so there is nothing to redial.
    assert source.reconnects is False

    ticks = []
    async for tick in source:
        ticks.append(tick)
        if len(ticks) == 2:
            break

    assert ticks[0].as_of == started
    # Advanced by the clamped gap, not by the recorded 30s. Advancing by the
    # recorded distance while sleeping the clamped one is what dated ticks
    # into the future, and a future-dated tick makes the CAS reject every real
    # one after it until the key expires.
    assert ticks[1].as_of == started + timedelta(milliseconds=MAX_GAP_MS)
    assert slept == [MAX_GAP_MS]


@pytest.mark.asyncio
async def test_live_mode_never_runs_ahead_of_the_clock(tmp_path: Path):
    """Emitted timestamps must not outpace the wall clock they are paced against."""
    path = write(
        tmp_path,
        [record(as_of=f"2026-08-05T14:{23 + n}:00+00:00") for n in range(5)],
    )
    clock = [datetime(2030, 1, 1, tzinfo=UTC)]

    async def sleeper(millis: int) -> None:
        clock[0] += timedelta(milliseconds=millis)

    source = ReplayTickSource(path, mode="live", sleeper=sleeper, now=lambda: clock[0])
    seen = 0
    async for tick in source:
        assert tick.as_of <= clock[0], "emitted a tick dated in the future"
        seen += 1
        if seen == 12:  # more than one pass, so the per-pass rebase is covered
            break


@pytest.mark.asyncio
async def test_live_mode_preserves_a_recorded_out_of_order_frame(tmp_path: Path):
    """The sleep floors at zero; the timestamp does not.

    Without this the replay could never reproduce an out-of-order delivery,
    which is the one condition the last-price CAS exists to survive.
    """
    path = write(
        tmp_path,
        [
            record(as_of="2026-08-05T14:23:12+00:00"),
            record(as_of="2026-08-05T14:23:11+00:00"),
        ],
    )
    slept: list[int] = []

    async def sleeper(millis: int) -> None:
        slept.append(millis)

    source = ReplayTickSource(
        path,
        mode="live",
        sleeper=sleeper,
        now=lambda: datetime(2030, 1, 1, tzinfo=UTC),
    )
    ticks = []
    async for tick in source:
        ticks.append(tick)
        if len(ticks) == 2:
            break

    assert ticks[1].as_of < ticks[0].as_of
    assert slept == [0]


@pytest.mark.asyncio
async def test_live_mode_loops_with_a_fresh_rebase(tmp_path: Path):
    """A second pass at the original timestamps would be rejected wholesale."""
    path = write(tmp_path, [record(as_of="2026-08-05T14:23:00+00:00")])
    clock = [datetime(2030, 1, 1, tzinfo=UTC)]

    async def sleeper(millis: int) -> None:
        clock[0] += timedelta(milliseconds=millis)

    source = ReplayTickSource(path, mode="live", sleeper=sleeper, now=lambda: clock[0])

    seen = []
    async for tick in source:
        seen.append(tick.as_of)
        clock[0] += timedelta(seconds=1)
        if len(seen) == 3:
            break

    assert seen == sorted(seen)
    assert len(set(seen)) == 3


def test_an_unknown_mode_fails_at_construction(tmp_path: Path):
    path = write(tmp_path, [record()])
    with pytest.raises(ValueError, match="unknown replay mode"):
        ReplayTickSource(path, mode="fast")


# -- the null source ----------------------------------------------------------


@pytest.mark.asyncio
async def test_the_null_source_yields_nothing_and_promises_nothing():
    source = NullTickSource()
    assert source.expects_continuous_ticks is False
    assert source.reconnects is False
    assert [t async for t in source] == []


def test_build_source_defaults_to_none():
    assert isinstance(build_source("none", "", "once"), NullTickSource)


def test_replay_without_a_path_names_the_variable():
    with pytest.raises(ValueError, match="STREAM_REPLAY_PATH"):
        build_source("replay", "", "once")


def test_an_unknown_source_kind_names_what_is_valid():
    with pytest.raises(ValueError, match="unknown STREAM_SOURCE"):
        build_source("kafka", "", "once")


def test_a_websocket_source_refuses_to_be_built_without_a_stop_event():
    """Not a defensive nicety. recv() blocks until the next trade, and the
    streamer's loops are gathered rather than cancelled, so a source with no
    way to hear about shutdown holds the process open until the container
    kills it -- losing the final flush. Better to fail at construction, where
    the message can say so, than at 2am on a quiet market."""
    with pytest.raises(ValueError, match="requires a stopping event"):
        build_source("binance", "", "once")


def test_the_binance_source_is_built_without_credentials():
    source = build_source("binance", "", "once", stopping=asyncio.Event())
    assert source.name == "binance"
    assert source.expects_continuous_ticks is True
    assert source.reconnects is True


def test_a_websocket_source_always_reconnects_even_when_silence_is_expected():
    """The two flags, on a real provider. Finnhub's market closes, so its
    silence is not a fault -- and its socket must still be redialled."""
    settings_module.get_settings.cache_clear()
    with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": "test-token"}):
        source = build_source("finnhub", "", "once", stopping=asyncio.Event())
    settings_module.get_settings.cache_clear()

    assert source.name == "finnhub_ws", "STREAM_SOURCE names the feed, src names the provenance"
    assert source.expects_continuous_ticks is False
    assert source.reconnects is True


def test_finnhub_without_a_key_names_the_environment_variable():
    settings_module.get_settings.cache_clear()
    with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": ""}):
        with pytest.raises(MissingSecretError, match="FINNHUB_API_KEY"):
            build_source("finnhub", "", "once", stopping=asyncio.Event())
    settings_module.get_settings.cache_clear()


# -- what a replayed tick claims about where it came from ----------------------


@pytest.mark.asyncio
async def test_a_replayed_capture_is_not_emitted_under_the_real_providers_name(
    tmp_path: Path,
):
    """The wiring test, and it exists because mutation testing found it missing.

    `replayed_src` had its own tests and nothing asserted that the replay path *calls*
    it -- so reverting the one line in `_at` passed all twelve provenance tests. That
    is Unit 6b's lesson exactly: a pure tested function nothing calls gates nothing.

    A fixture states its own `src`, and one captured from a live endpoint states the
    real provider's name. Emitting it unchanged puts `finnhub_ws` into Redis for a
    price rebased onto a clock it never saw -- the original provenance defect, and a
    worse version of it, because `MARKET_SOURCES` would pass the name.
    """
    async def sleeper(millis: int) -> None:
        return None

    path = write(tmp_path, [record(src="finnhub_ws", as_of="2026-08-05T14:23:00+00:00")])
    started = datetime(2030, 1, 1, tzinfo=UTC)
    source = ReplayTickSource(path, mode="live", sleeper=sleeper, now=lambda: started)

    # `live` loops internally and never returns, so the iteration has to be bounded.
    ticks = []
    async for tick in source:
        ticks.append(tick)
        break

    assert ticks, "precondition: the fixture produced a tick"
    assert ticks[0].src == "replay:finnhub_ws"
    assert ticks[0].src != "finnhub_ws", (
        "a replayed capture must not reach Redis under the name of a live feed"
    )


@pytest.mark.asyncio
async def test_once_mode_marks_the_source_too(tmp_path: Path):
    """`once` mode keeps the recorded timestamps, so it is the mode where a reader is
    least likely to be misled about *when* -- and still must not be misled about
    *where*. Both modes go through `_at`, and asserting the quieter one is what stops a
    later refactor marking only the rebasing path.
    """
    path = write(tmp_path, [record(src="binance", as_of="2026-08-05T14:23:00+00:00")])
    source = ReplayTickSource(path, mode="once")

    ticks = [t async for t in source]

    assert [t.src for t in ticks] == ["replay:binance"]
