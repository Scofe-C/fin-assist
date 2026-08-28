"""The whole tick path: replay file -> Redis last price + Postgres minute bars.

Unlike the other contract files this one runs the real wiring -- the app's own
connection pool and Redis client, not a fixture's -- because the thing being
checked is that the pieces are connected, and a test that supplies its own
connections would pass with the streamer wired to nothing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pytest
import pytest_asyncio

from app.services.ingest_stream import TickPipeline
from app.services.stream_sources import ReplayTickSource
from app.store import lastprice as lp
from tests.contract.conftest import target_redis_url, target_url

pytestmark = pytest.mark.asyncio

# In the past, and inside the pre-created partition range (minute_bar goes one
# month back). Far enough from now that a dev streamer replaying onto the
# current clock cannot collide with these rows.
#
# The past rather than the future specifically: the pipeline drops ticks dated
# beyond MAX_CLOCK_SKEW ahead, so a fixture set in the future would be rejected
# by the very guard the suite below tests.
BUCKET = datetime(2026, 7, 10, 14, 23, 0, tzinfo=UTC)
LATER = BUCKET + timedelta(minutes=1)


@pytest_asyncio.fixture
async def wired(redis_client, db_available, monkeypatch):
    """Point the app's own pool and client at the test services.

    Committed, not rolled back: the pipeline uses the pool, which commits on
    block exit. So the instrument and every bar it writes are removed by hand
    at the end -- an earlier unit had a contract test leak committed rows and
    break four unrelated tests, and the lesson was that cleanup has to be
    unconditional rather than best-effort.
    """
    import psycopg
    from psycopg.rows import dict_row

    from app.settings import get_settings
    from app.store import db as db_module
    from app.store import redis as redis_module

    scratch_redis = urlunparse(urlparse(target_redis_url())._replace(path="/15"))
    monkeypatch.setenv("DATABASE_URL", target_url())
    monkeypatch.setenv("REDIS_URL", scratch_redis)
    get_settings.cache_clear()

    admin = await psycopg.AsyncConnection.connect(target_url(), row_factory=dict_row)
    cur = await admin.execute(
        """
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('crypto', 'CRYPTO', 'TEST.PIPELINE', 'USD', 'contract test')
        RETURNING id
        """
    )
    instrument_id = (await cur.fetchone())["id"]
    await admin.commit()

    await db_module.open_pool()
    await redis_module.open_client()
    try:
        yield instrument_id
    finally:
        await redis_module.close_client()
        await db_module.close_pool()
        await admin.execute("DELETE FROM minute_bar WHERE instrument_id=%s", (instrument_id,))
        await admin.execute("DELETE FROM instrument WHERE id=%s", (instrument_id,))
        await admin.commit()
        await admin.close()
        get_settings.cache_clear()


def write_replay(tmp_path: Path, records: list[dict]) -> Path:
    path = tmp_path / "replay.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def rec(instrument_id: int, second: int, price: str, seq: int, **extra) -> dict:
    base = {
        "instrument_id": instrument_id,
        "src": "replay",
        "as_of": (BUCKET + timedelta(seconds=second)).isoformat(),
        "price": price,
        "seq": seq,
    }
    base.update(extra)
    return base


async def new_pipeline(source_name: str = "test") -> TickPipeline:
    pipeline = TickPipeline(source_name=source_name, expects_ticks=False)
    await pipeline.refresh_instruments(force=True)
    return pipeline


async def test_a_replay_lands_in_both_stores(wired, tmp_path, redis_client):
    iid = wired
    path = write_replay(
        tmp_path,
        [
            rec(iid, 1, "100.00", 1, volume="1"),
            rec(iid, 20, "105.00", 2, volume="2"),
            rec(iid, 40, "98.00", 3, volume="3"),
            rec(iid, 70, "101.00", 4, volume="4"),
        ],
    )
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    assert pipeline.counters.accepted == 4
    assert pipeline.counters.rejected == 0

    stored = await lp.get(redis_client, iid)
    assert stored is not None
    assert stored.price == Decimal("101.00")

    # Only the completed minute. The 14:24 bar is still being built.
    assert await pipeline.flush(now=LATER + timedelta(seconds=30)) == 1

    from app.store.db import connection

    async with connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM minute_bar WHERE instrument_id=%s ORDER BY bucket", (iid,)
        )
        rows = await cur.fetchall()

    assert [row["bucket"] for row in rows] == [BUCKET]
    assert rows[0]["open"] == Decimal("100")
    assert rows[0]["high"] == Decimal("105")
    assert rows[0]["low"] == Decimal("98")
    assert rows[0]["close"] == Decimal("98")
    assert rows[0]["tick_count"] == 3
    assert rows[0]["volume"] == Decimal("6")


async def test_rejected_ticks_stay_out_of_the_bar(wired, tmp_path):
    """tick_count is a data-quality signal; a redelivery must not inflate it."""
    iid = wired
    path = write_replay(
        tmp_path,
        [
            rec(iid, 1, "100.00", 1),
            rec(iid, 1, "100.00", 1),  # exact redelivery
            rec(iid, 20, "105.00", 2),
            rec(iid, 10, "999.00", 3),  # arrived out of order
        ],
    )
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    assert (pipeline.counters.accepted, pipeline.counters.rejected) == (2, 2)
    await pipeline.flush(now=LATER)

    from app.store.db import connection

    async with connection() as conn:
        cur = await conn.execute("SELECT * FROM minute_bar WHERE instrument_id=%s", (iid,))
        row = await cur.fetchone()
    assert row["tick_count"] == 2
    assert row["high"] == Decimal("105")  # the 999.00 straggler never landed


async def test_an_unknown_instrument_is_counted_and_does_not_poison_the_batch(
    wired, tmp_path
):
    iid = wired
    path = write_replay(
        tmp_path,
        [rec(iid, 1, "100.00", 1), rec(987_654_321, 2, "50.00", 1), rec(iid, 30, "102.00", 2)],
    )
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    assert pipeline.counters.unknown_instrument == 1
    assert pipeline.counters.accepted == 2
    # The flush still succeeds. Letting the unknown id through would fail the
    # whole batch on the foreign key, and the retry would fail it again.
    assert await pipeline.flush(now=LATER) == 1


async def test_a_restart_inside_a_minute_merges_the_two_halves(wired, tmp_path):
    """The reason store.bars merges per column instead of overwriting."""
    iid = wired
    before = write_replay(tmp_path, [rec(iid, 1, "100.00", 1, volume="1")])
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(before, mode="once"):
        await pipeline.ingest(tick)
    await pipeline.flush_final()  # what shutdown does

    after_path = tmp_path / "after.jsonl"
    after_path.write_text(
        json.dumps(rec(iid, 45, "108.00", 2, volume="4")) + "\n", encoding="utf-8"
    )
    resumed = await new_pipeline()
    async for tick in ReplayTickSource(after_path, mode="once"):
        await resumed.ingest(tick)
    await resumed.flush(now=LATER)

    from app.store.db import connection

    async with connection() as conn:
        cur = await conn.execute("SELECT * FROM minute_bar WHERE instrument_id=%s", (iid,))
        rows = await cur.fetchall()

    assert len(rows) == 1
    assert rows[0]["open"] == Decimal("100")
    assert rows[0]["close"] == Decimal("108")
    assert rows[0]["high"] == Decimal("108")
    assert rows[0]["low"] == Decimal("100")
    assert rows[0]["tick_count"] == 2
    assert rows[0]["volume"] == Decimal("5")


async def test_a_tick_from_the_future_is_dropped_rather_than_stored(wired, redis_client):
    """One future-dated tick would otherwise freeze the price until the TTL.

    The CAS keeps the highest timestamp it has seen, so a source with a fast
    clock does not produce a wrong price once -- it produces a price that
    rejects every real tick after it while still looking fresh to readers.
    """
    from app.domain.ticks import Tick
    from app.services.ingest_stream import MAX_CLOCK_SKEW

    iid = wired
    pipeline = await new_pipeline()
    future = datetime.now(UTC) + MAX_CLOCK_SKEW + timedelta(seconds=30)
    await pipeline.ingest(
        Tick(instrument_id=iid, price=Decimal("999"), as_of=future, src="broken", seq=1)
    )

    assert pipeline.counters.future_dated == 1
    assert pipeline.counters.accepted == 0
    assert await lp.get(redis_client, iid) is None

    # And a normal tick still lands, which it would not have if the future one
    # had been stored.
    now = datetime.now(UTC)
    await pipeline.ingest(
        Tick(instrument_id=iid, price=Decimal("100"), as_of=now, src="replay", seq=2)
    )
    stored = await lp.get(redis_client, iid)
    assert stored is not None
    assert stored.price == Decimal("100")


async def test_clock_skew_inside_the_tolerance_is_accepted(wired, redis_client):
    """Providers' clocks are not ours; a few seconds ahead is normal."""
    from app.domain.ticks import Tick
    from app.services.ingest_stream import MAX_CLOCK_SKEW

    iid = wired
    pipeline = await new_pipeline()
    slightly_ahead = datetime.now(UTC) + MAX_CLOCK_SKEW - timedelta(seconds=5)
    await pipeline.ingest(
        Tick(instrument_id=iid, price=Decimal("101"), as_of=slightly_ahead, src="p", seq=1)
    )
    assert pipeline.counters.accepted == 1


async def test_status_reports_absent_rather_than_zero_before_the_first_tick(wired):
    pipeline = await new_pipeline()
    assert pipeline.status().last_tick_at is None


async def test_status_counts_what_happened(wired, tmp_path):
    iid = wired
    path = write_replay(tmp_path, [rec(iid, 1, "100.00", 1), rec(iid, 1, "100.00", 1)])
    pipeline = await new_pipeline("replay:test")
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    status = pipeline.status()
    assert status.source == "replay:test"
    assert (status.accepted, status.rejected) == (1, 1)
    assert status.last_tick_at is not None


async def test_the_rejected_quantity_is_counted_and_the_unknown_half_kept_apart(
    wired, tmp_path
):
    """Sizing the loss, not just counting it.

    A rejected tick never reaches the accumulator, so its quantity never reaches
    `minute_bar.volume`. The count alone cannot say how much: measured on one
    recorded capture the rejections carried 41.7% of the volume against 31.2% of
    the ticks, and 16 trades is not a rate. So the pipeline reports the quantity.

    The unknown half is kept apart rather than summed as zero, for the reason
    `minute_bar.volume` goes NULL on an unknown component: a sum that swallowed
    them would understate the understatement.
    """
    iid = wired
    path = write_replay(
        tmp_path,
        [
            rec(iid, 20, "105.00", 2, volume="7"),
            rec(iid, 10, "999.00", 3, volume="300"),  # older: rejected, carries 300
            rec(iid, 11, "998.00", 4),               # older and no quantity at all
            rec(iid, 12, "997.00", 5, volume="0.5"),  # older, fractional
        ],
    )
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    counters = pipeline.counters
    assert (counters.accepted, counters.rejected) == (1, 3)
    assert counters.rejected_volume == Decimal("300.5"), "fractional, and not rounded"
    assert counters.rejected_volume_unknown == 1, "not folded into the sum as a zero"

    status = pipeline.status()
    assert status.rejected_volume == Decimal("300.5")
    assert status.rejected_volume_unknown == 1


async def test_an_accepted_tick_adds_nothing_to_the_rejected_quantity(wired, tmp_path):
    """The control. A counter that also counted accepted quantity would report a
    loss on every healthy feed, which is the reading this series exists to refuse."""
    iid = wired
    path = write_replay(
        tmp_path, [rec(iid, 1, "100.00", 1, volume="11"), rec(iid, 2, "101.00", 2, volume="13")]
    )
    pipeline = await new_pipeline()
    async for tick in ReplayTickSource(path, mode="once"):
        await pipeline.ingest(tick)

    assert pipeline.counters.rejected == 0
    assert pipeline.counters.rejected_volume == Decimal(0)
    assert pipeline.counters.rejected_volume_unknown == 0
