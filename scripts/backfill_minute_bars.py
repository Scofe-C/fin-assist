"""Backfill one UTC day of minute bars per registered source, so `1D` can be drawn.

    uv run python scripts/backfill_minute_bars.py --sessions 5
    uv run python scripts/backfill_minute_bars.py --session 2026-08-17 --dry-run
    uv run python scripts/backfill_minute_bars.py --session 2026-08-17 --symbols AAPL

THIS IS NOT A GATE. It makes network calls and writes to the database, so it is never in
check_all.py.

**There is deliberately no scheduled minute poll.** `1D` needs one settled session, not a
continuous feed, and a nightly job writing 8,000 rows a day for a chart nobody may open is
a cost with no asked-for benefit. The streamer already covers today for the instruments it
is pointed at. If a scheduled version is ever wanted, it belongs beside `daily_bars` in the
Block 01 job list with its own `trading_day`, and this script is the thing to lift.

## The two refusals, both loud

**A date already carrying rows from a different `src` is refused** unless `--force`.
`upsert_minute_bars` is a column-wise merge -- it takes `GREATEST` of the highs, sums the
volume and overwrites `src` -- so backfilling a day the streamer already wrote produces a
row whose `src` names one provider and whose `volume` and `tick_count` are two providers
added together. That is the provenance defect ARCHITECTURE tracks by name, arriving through
a different door. The streamer writes `binance` and this writes `binance_rest`, so the two
are distinguishable *before* the merge and indistinguishable after it.

**A month with no partition is refused before any network call.** Same reasoning as the
daily backfill: a row landing in `minute_bar_default` makes that month's real partition
uncreatable, because attaching one revalidates DEFAULT's constraint.

## What a session actually contains

Not 1,440 bars per instrument. A US equity answers about 865 across sixteen hours of
extended-hours trading, because a minute nothing printed in has no bar; a 24-hour crypto
pair answers close to 1,440. Both are correct, and the consumer carries prices forward
across the gaps -- see `domain/series.intraday_series`.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.domain.ticks import MinuteBar  # noqa: E402
from app.providers.base import ProviderMinuteBar, rest_client  # noqa: E402
from app.services import ingest_poll  # noqa: E402
from app.services.partitions import ensure_months, uncovered_months  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.store import instruments as instrument_store  # noqa: E402
from app.store.bars import upsert_minute_bars  # noqa: E402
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


def to_rows(bars: list[ProviderMinuteBar], instrument_id: int, src: str) -> list[MinuteBar]:
    """Provider bars -> storable rows.

    `tick_count` takes the provider's trade count rather than 1. The column exists to say
    whether a bar rests on one print or thousands, and a REST decoder that wrote 1 would
    claim every minute of AAPL was a single trade.
    """
    return [
        MinuteBar(
            instrument_id=instrument_id,
            bucket=bar.bucket,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            tick_count=bar.trades,
            src=src,
        )
        for bar in bars
    ]


async def foreign_sources(
    conn: AsyncConnection, instrument_id: int, start: datetime, end: datetime, src: str
) -> list[str]:
    """Which other writers already have rows in this window for this instrument."""
    cur = await conn.execute(
        """
        SELECT DISTINCT src
        FROM minute_bar
        WHERE instrument_id = %s AND bucket >= %s AND bucket < %s AND src <> %s
        """,
        (instrument_id, start, end, src),
    )
    return sorted(row["src"] for row in await cur.fetchall())


async def backfill(
    *, sessions: list[date], symbols: list[str] | None, force: bool, dry_run: bool
) -> int:
    conn = await AsyncConnection.connect(host_url(), row_factory=dict_row, autocommit=False)
    try:
        span = months_between(
            month_start(min(sessions)), next_month(month_start(max(sessions)))
        )
        missing = await uncovered_months(conn, "minute_bar", span)
        if missing:
            created = await ensure_months(
                conn, "minute_bar", min(sessions), max(sessions) + timedelta(days=1)
            )
            print(f"minute_bar: {len(created)} partition(s) created {created}")
            # Its own committed transaction, before the first insert.
            await conn.commit()

        total = 0
        refused = 0
        for session in sessions:
            start = datetime(session.year, session.month, session.day, tzinfo=UTC)
            end = start + timedelta(days=1)
            print(f"\nsession {session}  [{start.isoformat()} .. {end.isoformat()})")

            for src in sorted(ingest_poll.MINUTE_FETCHERS):
                fetch = ingest_poll.MINUTE_FETCHERS[src]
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
                    print(f"  {src:13} SKIP no credential configured")
                    continue

                async with rest_client(headers=headers) as client:
                    for symbol, instrument_id in sorted(wanted.items()):
                        others = await foreign_sources(conn, instrument_id, start, end, src)
                        if others and not force:
                            print(
                                f"  {src:13} {symbol:10} REFUSED {others} already wrote this "
                                "window; merging would sum two providers' volume under one "
                                "src. Re-run with --force to overwrite."
                            )
                            refused += 1
                            continue
                        bars = await fetch(client, symbol, start, end)
                        if dry_run:
                            covered = (
                                f"{bars[0].bucket:%H:%M} .. {bars[-1].bucket:%H:%M}"
                                if bars
                                else "nothing"
                            )
                            print(f"  {src:13} {symbol:10} {len(bars):5} bars  {covered}")
                            continue
                        written = await upsert_minute_bars(
                            conn, to_rows(bars, instrument_id, src)
                        )
                        total += written
                        print(f"  {src:13} {symbol:10} {written:5} bars written")

        if dry_run:
            print("\ndry run, nothing written")
        else:
            await conn.commit()
            print(f"\ncommitted {total} minute bar(s)")
        if refused:
            print(f"{refused} symbol(s) refused; nothing of theirs was written")
        return 1 if refused and not dry_run else 0
    finally:
        await conn.close()


def parse_sessions(args: argparse.Namespace) -> list[date]:
    """The dates to fetch, newest last.

    `--sessions N` counts back from the newest day the equity tape will answer for, which
    is **two** days ago rather than yesterday: measured, `feed=sip` refuses a window whose
    end is yesterday once the day has rolled over in UTC. That is the same embargo the
    nightly `daily_bars` job runs into, and here it is a default rather than a discovery.
    """
    if args.session:
        return [date.fromisoformat(args.session)]
    newest = ingest_poll.settled_utc_day() - timedelta(days=1)
    return [newest - timedelta(days=i) for i in range(args.sessions - 1, -1, -1)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--session", help="one UTC date, e.g. 2026-08-17")
    group.add_argument(
        "--sessions",
        type=int,
        default=3,
        help="how many days back from the newest the tape will answer for (default 3)",
    )
    parser.add_argument("--symbols", nargs="*", help="provider symbols; default is every alias")
    parser.add_argument(
        "--force",
        action="store_true",
        help="write even where another src already covered the window (see the docstring)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if sys.platform == "win32":
        # psycopg3's async path cannot run on the Proactor loop.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    print(f"started {datetime.now(UTC).isoformat()}")
    return asyncio.run(
        backfill(
            sessions=parse_sessions(args),
            symbols=args.symbols,
            force=args.force,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
