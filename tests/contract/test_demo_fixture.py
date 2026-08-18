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
    impossible, missing_bar, checked, unchecked = [], [], 0, set()
    for row in priced_rows():
        key = (row["instrument"], row["trade_date"])
        if key not in bars:
            # A symbol with *some* bars but not this date is a hole in the backfill,
            # which must fail rather than quietly shrink what this test covers.
            if row["instrument"] in covered:
                missing_bar.append(row["external_id"])
            else:
                unchecked.add(row["instrument"])
            continue
        low, high = bars[key]
        price = Decimal(row["price"])
        checked += 1
        if not low <= price <= high:
            impossible.append(f"{row['external_id']}: {price} outside {low}..{high}")

    if checked == 0:
        pytest.skip(
            f"no daily_bar rows for any dated trade (unchecked: {sorted(unchecked)}); "
            "run scripts/backfill_daily_bars.py"
        )
    assert impossible == []
    assert missing_bar == [], "the series is present but not that day -- a partial backfill"
