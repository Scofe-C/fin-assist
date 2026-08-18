"""The demo ledger's prices, against the days they claim to have happened on.

`fixtures/portfolio/demo_txns.jsonl` is hand-written, and its first draft was written
to look plausible beside `fixtures/ticks/dev.jsonl` -- which was also hand-written. Two
fictions agreeing with each other is what made it survive review: every one of the
eight crypto prices was outside its own day's real high and low, one of them by a
factor of two.

A trade at a price the instrument never traded at that day is not a judgement call, so
this is a test rather than a note. It reads `daily_bar`, which only the poller writes,
and therefore **skips rather than passes** where there is no bar.

**Unit 19 is what this file was waiting for, and it fired.** The six equities had no bar
provider, so their prices were pinned as unchecked and the docstring said the failure that
would cause was the point. Alpaca landed, and all nineteen equity prices were outside their
own session's range -- AAPL recorded at 729.80 on a day it traded 235.03..238.19, JPM at
188 on a day it traded 289.53..292.48. Self-consistent fiction again, and this time the
fiction included an invented 4:1 AAPL split in 2026 that the pre-split prices were chosen
to match. The fixture now reads every price off the tape, and its split is NVDA's real 10:1
of 2024-06-10.

**And the guard had a defect of its own that only real data could show.** A `dividend`
row's `price` is the per-share cash amount, not a price the share traded at, so
range-checking it reported every dividend as impossible. That branch could never fire
before: the crypto rows pay no dividends and the equities were skipped entirely. A check
that has never run on the shape it is about is a check whose correctness is a guess.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

pytestmark = pytest.mark.asyncio

DATA_FILE = Path(__file__).resolve().parents[2] / "fixtures" / "portfolio" / "demo_txns.jsonl"

# Instruments whose recorded prices nobody can check, because no bar provider in this
# build can fetch them. **Empty since Unit 19**, and that is the assertion rather than a
# comment: a holding added here would be one whose prices are unverified, and the set is
# pinned so widening it is a decision somebody had to write down.
#
# MSFT is not in the demo ledger at all -- it is held via nothing, so it has no recorded
# price to check. It was in this set by symbol rather than by having a row.
UNVERIFIABLE_WITHOUT_A_DAILY_SOURCE: set[str] = set()

# `price` on these kinds is a price the instrument traded at, and only on these. A
# `dividend` carries the per-share cash amount, which is a different quantity in the same
# column -- range-checking it against the session's high and low reports every dividend as
# impossible, which is what happened the first time this file met a real equity bar.
TRADE_KINDS = {"buy", "sell"}


def priced_rows() -> list[dict]:
    rows = []
    for line in DATA_FILE.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if "_fixture" in record or record.get("price") is None:
            continue
        rows.append(record)
    return rows


async def test_every_recorded_price_is_one_that_day_actually_traded_at(conn):
    cur = await conn.execute(
        """
        SELECT i.display_symbol, b.bar_date, b.low, b.high
        FROM daily_bar b JOIN instrument i ON i.id = b.instrument_id
        WHERE b.adjust_kind = 'raw'
        """
    )
    bars = {(r["display_symbol"], r["bar_date"].isoformat()): (r["low"], r["high"])
            for r in await cur.fetchall()}

    cur = await conn.execute(
        """
        SELECT i.display_symbol, b.bar_date, b.close
        FROM daily_bar b JOIN instrument i ON i.id = b.instrument_id
        WHERE b.adjust_kind = 'raw'
        """
    )
    closes = {
        (r["display_symbol"], r["bar_date"].isoformat()): r["close"] for r in await cur.fetchall()
    }

    covered = {symbol for symbol, _ in bars}
    impossible, short_history, checked, no_source = [], [], 0, set()
    for row in priced_rows():
        key = (row["instrument"], row["trade_date"])
        if row["kind"] not in TRADE_KINDS:
            # A per-share dividend, checked against the invariant it actually has: it is
            # positive and cannot exceed the share price. That catches a misplaced decimal
            # point, which is the error this column is exposed to.
            amount = Decimal(row["price"])
            close = closes.get(key)
            if close is not None and not (0 < amount < close):
                impossible.append(
                    f"{row['external_id']}: per-share {row['kind']} of {amount} "
                    f"against a close of {close}"
                )
            continue
        if key not in bars:
            # Two different states. A symbol with no bars at all has no daily source
            # in this build; a symbol with bars but not this date has a short
            # backfill, and the difference decides whether this check *could* run.
            if row["instrument"] in covered:
                short_history.append(row["external_id"])
            else:
                no_source.add(row["instrument"])
            continue
        low, high = bars[key]
        price = Decimal(row["price"])
        checked += 1
        if not low <= price <= high:
            impossible.append(f"{row['external_id']}: {price} outside {low}..{high}")

    # First, and unconditionally: a contradiction found is a defect however little of
    # the fixture the local database can cover.
    assert impossible == []

    if checked == 0 or short_history:
        pytest.skip(
            f"checked {checked} of {len(priced_rows())} dated prices; no daily_bar for "
            f"{sorted(short_history) or sorted(no_source)}. "
            "run scripts/backfill_daily_bars.py --years 3"
        )

    # Pinned rather than merely tolerated, because a green run that quietly checked ten
    # of sixteen prices is the shape this repo has paid for twice. This set is the list
    # of prices nobody has ever verified; it shrinks to empty when Alpaca lands, and
    # the failure that causes is the point.
    assert no_source == UNVERIFIABLE_WITHOUT_A_DAILY_SOURCE, (
        "the set of holdings whose recorded prices nobody has ever checked changed. It is "
        "empty, and the way to keep it empty is to backfill the new instrument rather than "
        "to widen this set. If a provider genuinely cannot fetch it, add it here and say "
        "so in the fixture header -- and expect this check to start failing the day one "
        "can, because that is what happened to the six equities in Unit 19"
    )
