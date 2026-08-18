"""The demo ledger's prices, against the days they claim to have happened on.

`fixtures/portfolio/demo_txns.jsonl` is hand-written, and its first draft was written
to look plausible beside `fixtures/ticks/dev.jsonl` -- which was also hand-written. Two
fictions agreeing with each other is what made it survive review: every one of the
eight crypto prices was outside its own day's real high and low, one of them by a
factor of two.

A trade at a price the instrument never traded at that day is not a judgement call, so
this is a test rather than a note. It reads `daily_bar`, which only the poller writes,
and therefore **skips rather than passes** where there is no bar -- the six equities
have no daily source until Alpaca, so their prices are reported as unchecked.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

pytestmark = pytest.mark.asyncio

DATA_FILE = Path(__file__).resolve().parents[2] / "fixtures" / "portfolio" / "demo_txns.jsonl"

# The equities. No bar provider in this build can fetch them, so their recorded
# prices are unverified -- which the fixture header says out loud and this pins.
UNVERIFIABLE_WITHOUT_A_DAILY_SOURCE = {"AAPL", "MSFT", "NVDA", "JPM", "XOM", "KO"}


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

    covered = {symbol for symbol, _ in bars}
    impossible, short_history, checked, no_source = [], [], 0, set()
    for row in priced_rows():
        key = (row["instrument"], row["trade_date"])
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
        "the set of holdings whose recorded prices nobody has ever checked changed. "
        "If a bar source arrived for one of them, remove it here -- and expect the "
        "check to start failing if those prices were invented. If a *new* holding is "
        "in the set, add it only after confirming no provider in this build can fetch "
        "its bars; otherwise backfill it instead of widening this set"
    )
