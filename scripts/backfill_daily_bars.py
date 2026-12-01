"""Backfill years of daily bars and FX rates, for every registered bar source.

    uv run python scripts/backfill_daily_bars.py --years 3 --extend-partitions
    uv run python scripts/backfill_daily_bars.py --symbols BTCUSDT --years 1
    uv run python scripts/backfill_daily_bars.py --symbols AAPL --years 3 --dry-run
    uv run python scripts/backfill_daily_bars.py --dry-run

THIS IS NOT A GATE. It makes network calls and writes to the database, so it is
never in check_all.py.

A source whose credential is missing is **skipped and named**, not fatal: the keyless
providers still have to run. Alpaca returns two series per symbol -- the observed OHLC and
the split-and-dividend-adjusted one -- so its bar count is about twice its session count,
which is the arithmetic to expect rather than a bug.

The nightly `daily_bars` job reaches back a week at most, deliberately -- a job
that silently backfills three years is a job whose cost nobody predicted. This is
where the long reach lives.

`--extend-partitions` runs first and **commits before any insert**. A row that
falls into `daily_bar_default` does not merely raise the ops gauge: Postgres then
refuses to create that month's real partition, because attaching one revalidates
DEFAULT's implicit constraint. Migrations 003 and 032 pre-create 37 months back
from the day they ran, so three years fits today and the flag is a safety valve
rather than the normal path.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.providers import binance_rest  # noqa: E402
from app.providers.base import RAW, rest_client  # noqa: E402
from app.services import ingest_poll  # noqa: E402
from app.services.partitions import (  # noqa: E402
    default_partition_rows,
    ensure_months,
    uncovered_months,
)
from app.settings import get_settings  # noqa: E402
from app.store import instruments as instrument_store  # noqa: E402
from app.store.bars import latest_daily  # noqa: E402
from app.store.partitions import month_start, months_between, next_month  # noqa: E402

FALLBACK_URL = "postgresql://fin:fin@localhost:5432/fin"


def host_url() -> str:
    """Where to reach Postgres from the host; inside compose the name differs."""
    from os import environ
    from urllib.parse import urlsplit

    override = environ.get("TEST_DATABASE_URL")
    if override:
        return override
    configured = get_settings().database_url
    if urlsplit(configured).hostname in ("postgres", "redis"):
        return FALLBACK_URL
    return configured


async def backfill(*, years: int, symbols: list[str] | None, extend: bool, dry_run: bool) -> int:
    conn = await AsyncConnection.connect(host_url(), row_factory=dict_row, autocommit=False)
    try:
        through = ingest_poll.settled_utc_day()
        start = binance_rest.days_back(through, years)
        print(f"window {start} .. {through}  ({years}y)")

        if extend:
            created = await ensure_months(conn, "daily_bar", start, through)
            print(f"daily_bar: {len(created)} partition(s) created {created}")
            # Its own transaction, committed before the first insert.
            await conn.commit()

        # Every month in the window, not just its two endpoints. A three-year
        # backfill spans ~37 months, and checking only the ends left ~35 of them
        # unexamined -- so the refusal that exists to fire *before* any network call
        # did not, and `write_bars` raised PartitionGapError after the fetch instead.
        missing = await uncovered_months(
            conn, "daily_bar", months_between(month_start(start), next_month(month_start(through)))
        )
        if missing:
            print(f"REFUSED: no partition for {[m.isoformat() for m in missing]}")
            print("re-run with --extend-partitions")
            return 1

        # Every registered bar source, not one. This walked `binance_rest` alone while it
        # was the only fetcher, and the whole point of the registry is that the nightly
        # job and the backfill reach the same set -- a backfill that silently covered one
        # provider would leave a history the poller then believes it has caught up on.
        total = 0
        touched: set[int] = set()
        for src in sorted(ingest_poll.BAR_FETCHERS):
            fetch = ingest_poll.BAR_FETCHERS[src]
            aliases = await instrument_store.aliases_for(conn, src)
            wanted = {
                symbol: iid
                for symbol, iid in aliases.items()
                if symbols is None or symbol in symbols
            }
            if not wanted:
                print(f"  {src:13} no aliases match {symbols or 'anything'}")
                continue
            headers = ingest_poll.source_headers(src)
            if headers is None:
                # A skip and not a failure, for the reason `source_headers` documents: a
                # build with no key for one provider must still backfill the keyless ones,
                # and it must say which one did not run.
                print(f"  {src:13} SKIP no credential configured")
                continue

            async with rest_client(headers=headers) as client:
                for symbol, instrument_id in sorted(wanted.items()):
                    bars = await fetch(client, symbol, start, through)
                    touched.add(instrument_id)
                    if dry_run:
                        span = (
                            f"{min(b.bar_date for b in bars)} .. "
                            f"{max(b.bar_date for b in bars)}"
                            if bars
                            else "nothing"
                        )
                        kinds = ",".join(sorted({b.adjust_kind for b in bars})) or "-"
                        print(
                            f"  {src:13} {symbol:10} {len(bars):6} bars "
                            f"{kinds:9} {span}  (dry run)"
                        )
                        continue
                    written = await ingest_poll.write_bars(
                        conn, ingest_poll.bars_to_rows(bars, instrument_id, src)
                    )
                    total += written
                    span = (
                        f"{min(b.bar_date for b in bars)} .. {max(b.bar_date for b in bars)}"
                        if bars
                        else "nothing"
                    )
                    kinds = ",".join(sorted({b.adjust_kind for b in bars})) or "-"
                    print(f"  {src:13} {symbol:10} {written:6} bars {kinds:9} {span}")

        if not touched:
            print(f"no alias of any registered source matches {symbols or 'anything'}")
            return 1

        fx = await ingest_poll.poll_daily_fx(conn, through=through, lookback_days=years * 366)
        print(f"  fx        {fx.written:5} rates  skipped={fx.skipped} failures={fx.failures}")

        if dry_run:
            await conn.rollback()
            print("dry run: nothing written")
            return 0

        await conn.commit()
        stranded = await default_partition_rows(conn, "daily_bar")
        print(f"{total} bar(s) written; daily_bar_default holds {stranded} row(s)")
        if stranded:
            print("WARNING: rows in DEFAULT make those months' partitions uncreatable")
            return 1

        await _summary(conn, sorted(touched))
        return 0
    finally:
        await conn.close()


async def _summary(conn: AsyncConnection, instrument_ids: list[int]) -> None:
    cur = await conn.execute(
        """
        SELECT i.display_symbol, b.adjust_kind, count(*) AS bars,
               min(b.bar_date) AS first, max(b.bar_date) AS last
        FROM daily_bar b JOIN instrument i ON i.id = b.instrument_id
        WHERE b.instrument_id = ANY(%s)
        GROUP BY 1, 2 ORDER BY 1, 2
        """,
        (instrument_ids,),
    )
    print("\nstored:")
    for row in await cur.fetchall():
        print(
            f"  {row['display_symbol']:10} {row['adjust_kind']:5} {row['bars']:5} bars  "
            f"{row['first']} .. {row['last']}"
        )
    # `latest_daily` returns LatestClose, not a (date, close) tuple -- it gained an
    # `as_of` with the fourth pricing tier, and this caller is not a gate so nothing
    # caught the change. It crashed *after* the commit, which is the same shape as
    # try_agent_turn printing through a GBK console: a good run reported as a failure.
    latest = await latest_daily(conn, instrument_ids, adjust_kind=RAW)
    for instrument_id, close in sorted(latest.items()):
        print(f"  id {instrument_id}: last raw close {close.close} on {close.bar_date}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--years", type=int, default=3)
    ap.add_argument("--symbols", nargs="+", default=None, help="provider symbols; default all")
    ap.add_argument("--extend-partitions", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="fetch and report, write nothing")
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        # psycopg3's async path cannot run on the Proactor loop.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    print(f"started {datetime.now(UTC).isoformat()}")
    return asyncio.run(
        backfill(
            years=args.years,
            symbols=args.symbols,
            extend=args.extend_partitions,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
