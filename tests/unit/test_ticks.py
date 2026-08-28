"""domain.ticks -- the ordering rule and minute-bar aggregation. Zero I/O."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.money import NotFiniteError, parse, serialize
from app.domain.ticks import (
    NO_SEQ,
    STORED,
    InvalidTickError,
    MinuteBarAccumulator,
    Point,
    Tick,
    fold,
    from_epoch_ms,
    minute_bucket,
    supersedes,
    to_epoch_ms,
    verdict,
)
from tests.ordering_cases import CASES

T0 = datetime(2026, 8, 5, 14, 23, 0, tzinfo=UTC)


def tick(
    offset_seconds: int,
    price: str,
    *,
    iid: int = 1,
    seq: int = NO_SEQ,
    volume=None,
    src: str = "test",
) -> Tick:
    return Tick(
        instrument_id=iid,
        price=Decimal(price),
        as_of=T0 + timedelta(seconds=offset_seconds),
        src=src,
        seq=seq,
        volume=Decimal(volume) if volume is not None else None,
    )


def test_the_accumulators_src_follows_the_latest_tick():
    """src tracks close: both describe the most recent tick folded in.

    It used to be captured when the bucket opened and never updated, so this
    layer said "first provider" while the database upsert said "last" -- two
    opposite answers for one field from the two places that both produce it.
    """
    acc = MinuteBarAccumulator()
    acc.add(tick(0, "10", src="binance"))
    acc.add(tick(1, "11", src="finnhub_ws"))

    frozen = acc.close_through(T0 + timedelta(minutes=2))
    assert len(frozen) == 1
    assert frozen[0].src == "finnhub_ws"
    assert frozen[0].close == Decimal("11")


def test_a_single_provider_bar_keeps_its_src():
    acc = MinuteBarAccumulator()
    acc.add(tick(0, "10", src="binance"))
    acc.add(tick(1, "11", src="binance"))

    assert acc.close_through(T0 + timedelta(minutes=2))[0].src == "binance"


# -- validation ---------------------------------------------------------------


def test_naive_timestamp_is_rejected():
    with pytest.raises(InvalidTickError):
        Tick(instrument_id=1, price=Decimal("1"), as_of=datetime(2026, 8, 5), src="test")


@pytest.mark.parametrize("bad", ["0", "-1", "NaN", "Infinity"])
def test_non_positive_or_non_finite_price_is_rejected(bad: str):
    """A zero price is the AkShare-class silent-corruption failure arriving.

    It does not raise upstream, it just returns something wrong, and once it is
    stored it is indistinguishable from a real quote.
    """
    with pytest.raises(InvalidTickError):
        Tick(instrument_id=1, price=Decimal(bad), as_of=T0, src="test")


def test_negative_volume_is_rejected():
    with pytest.raises(InvalidTickError):
        Tick(instrument_id=1, price=Decimal("1"), as_of=T0, src="t", volume=Decimal("-1"))


# -- ordering rule ------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "stored", "candidate", "expected"),
    CASES,
    ids=[case[0] for case in CASES],
)
def test_supersedes_matches_the_case_table(label, stored, candidate, expected):
    cand = Point(*candidate)
    prev = Point(*stored) if stored is not None else None
    assert verdict(cand, prev) == expected, label
    # Derived, not a second rule: whatever the table says, the yes/no question has
    # exactly one answer and it is "did this move the last price".
    assert supersedes(cand, prev) is (expected == STORED), label


def test_supersedes_is_the_same_rule_the_lua_runs():
    """Marker: the Lua half of this is tests/contract/test_lastprice.py.

    Left here on purpose so someone editing the rule from this side finds the
    other implementation without having to know it exists.
    """
    from app.store.lastprice import CAS_UPSERT_LUA

    assert "as_of_ms" in CAS_UPSERT_LUA


# -- timestamps ---------------------------------------------------------------


def test_epoch_millis_round_trip():
    assert from_epoch_ms(to_epoch_ms(T0)) == T0


def test_millisecond_precision_survives():
    moment = T0 + timedelta(milliseconds=250)
    assert to_epoch_ms(moment) == to_epoch_ms(T0) + 250


def test_sub_millisecond_precision_is_truncated():
    """The stored resolution is milliseconds, and that is a contract, not an
    accident. Both providers we are heading for report milliseconds; the loss
    only shows up when a timestamp is built from the local clock, which is
    exactly where it does not matter. Asserted so the next person to compare a
    round-tripped timestamp to `datetime.now()` finds this instead of a
    baffling few-hundred-microsecond diff.
    """
    moment = T0.replace(microsecond=250_695)
    assert from_epoch_ms(to_epoch_ms(moment)) == T0.replace(microsecond=250_000)


def test_lexicographic_timestamp_order_is_not_chronological_order():
    """Why the stored timestamp is an integer.

    These two are the same instant formatted two ways, and one is a prefix of
    the other. As text the shorter sorts first; a later instant written in the
    longer form would therefore sort *before* an earlier one. Comparing
    integers has no such case.
    """
    terse = "2026-08-05T14:23:01Z"
    verbose = "2026-08-05T14:23:01.250000+00:00"
    assert verbose < terse  # as strings
    assert to_epoch_ms(datetime.fromisoformat(verbose)) > to_epoch_ms(
        datetime.fromisoformat(terse)
    )  # as instants


def test_minute_bucket_floors():
    assert minute_bucket(T0 + timedelta(seconds=59, microseconds=999999)) == T0


def test_minute_bucket_converts_to_utc():
    from datetime import timezone

    eastern = timezone(timedelta(hours=-4))
    local = datetime(2026, 8, 5, 10, 23, 45, tzinfo=eastern)
    assert minute_bucket(local) == T0


# -- aggregation --------------------------------------------------------------


def test_ohlc_is_first_max_min_last_not_sorted():
    bars = fold([tick(1, "10"), tick(2, "12"), tick(3, "8"), tick(4, "11")])
    assert len(bars) == 1
    bar = bars[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (
        Decimal("10"),
        Decimal("12"),
        Decimal("8"),
        Decimal("11"),
    )
    assert bar.tick_count == 4


def test_ticks_split_across_minutes():
    bars = fold([tick(10, "10"), tick(70, "20"), tick(130, "30")])
    assert [b.bucket for b in bars] == [T0, T0 + timedelta(minutes=1), T0 + timedelta(minutes=2)]


def test_instruments_do_not_share_a_bar():
    bars = fold([tick(1, "10", iid=1), tick(2, "99", iid=2)])
    assert {b.instrument_id: b.close for b in bars} == {1: Decimal("10"), 2: Decimal("99")}


def test_volume_sums_when_every_tick_has_one():
    bars = fold([tick(1, "10", volume="5"), tick(2, "11", volume="7")])
    assert bars[0].volume == Decimal("12")


def test_one_tick_without_volume_makes_the_total_unknown():
    """Not a partial sum. A number a reader cannot distrust is worse than None."""
    bars = fold([tick(1, "10", volume="5"), tick(2, "11")])
    assert bars[0].volume is None


def test_volume_absent_everywhere_is_none_not_zero():
    bars = fold([tick(1, "10"), tick(2, "11")])
    assert bars[0].volume is None


def test_close_through_leaves_the_current_minute_open():
    acc = MinuteBarAccumulator()
    acc.add(tick(10, "10"))
    acc.add(tick(70, "20"))
    bars = acc.close_through(T0 + timedelta(seconds=90))
    assert [b.bucket for b in bars] == [T0]
    assert acc.open_bars == 1


def test_a_tick_for_an_already_closed_minute_is_dropped_and_counted():
    """Reopening would let a late tick move a written bar's close backwards."""
    acc = MinuteBarAccumulator()
    acc.add(tick(10, "10"))
    acc.close_through(T0 + timedelta(seconds=90))
    assert acc.add(tick(20, "99")) is False
    assert acc.late_ticks == 1
    assert acc.close_through(T0 + timedelta(minutes=5)) == []


def test_flush_all_emits_the_in_progress_minute():
    acc = MinuteBarAccumulator()
    acc.add(tick(10, "10"))
    assert len(acc.flush_all()) == 1
    assert acc.open_bars == 0


def test_close_through_emits_in_bucket_order():
    acc = MinuteBarAccumulator()
    for offset in (130, 10, 70):
        acc.add(tick(offset, "10"))
    bars = acc.close_through(T0 + timedelta(minutes=5))
    assert [b.bucket for b in bars] == sorted(b.bucket for b in bars)


# -- money serialization ------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.50", "1.5"),
        ("100.00", "100"),
        ("0.000001", "0.000001"),
        ("61250.10", "61250.1"),
        ("0", "0"),
    ],
)
def test_serialize_is_canonical_and_never_scientific(raw: str, expected: str):
    assert serialize(Decimal(raw)) == expected
    assert "E" not in serialize(Decimal(raw))


def test_serialize_round_trips_through_parse():
    value = Decimal("61250.10")
    assert parse(serialize(value)) == value


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_decimals_never_reach_the_wire(bad: str):
    with pytest.raises(NotFiniteError):
        serialize(Decimal(bad))
