"""Load the simulated demo portfolio into `txn`. The first writer that table has had.

    uv run python scripts/seed_demo_portfolio.py
    uv run python scripts/seed_demo_portfolio.py --show      # read it back, write nothing

THIS IS NOT A GATE. It writes to the database and needs Postgres up, so it is
never added to check_all.py or to CI.

## Why a script and a data file, not a migration

Three seed migrations already exist (012, 013, 016) and this deliberately is not a
fourth.

`txn` is append-only: ARCHITECTURE.md's data-model rule is that corrections are
written as reversing records and rows are never `UPDATE`d or `DELETE`d. A seed
migration needs a `downgrade`, and the only downgrade available for inserted rows
is `DELETE FROM txn` -- so the migration that established the invariant's table
would be the first thing to break it. The three existing seed migrations delete
from `app_user`, `instrument`, `watchlist`, `alert_rule` and `daily_bar` on the way
down, and none of those is append-only.

Splitting it in two also gets something a migration could not: the data is a file
a person can read, diff and edit, and the mechanism is code with no data in it.
`fixtures/ticks/dev.jsonl` is the same arrangement -- synthetic hand-written data
in the repository, loaded by code, serving both development and a test.

## Idempotent structurally, not by convention

Every line carries an `external_id` and the rows are written with `source='csv'`,
against the existing `UNIQUE (user_id, source, external_id)` on `txn`. So the
insert is `ON CONFLICT DO NOTHING` and running this twice is a no-op that deletes
nothing and duplicates nothing. `source='csv'` is not a fudge: this is a file being
loaded, and `'manual'` would claim someone typed them in.

There is deliberately no `--reset` and no `--reverse`. Retracting demo data the
invariant-respecting way means writing reversing transactions, and `fold_positions`
refuses to fold those -- undoing a reversal has no rule yet. Offering a flag whose
output the reader cannot process would be worse than offering nothing. To start
over, `docker compose down -v`.

## The watchlist row is part of seeding a holding

Block 02 makes it the application layer's job -- not a trigger's -- to keep
`watchlist.tier = 'position'` in step with actually holding something, on the
grounds that a trigger would give a `txn` insert an implicit side effect and would
be hard to test. Only BTCUSDT is seeded onto the watchlist (migration 016), so
without this the held AAPL position would be invisible to everything watchlist-driven.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from psycopg import AsyncConnection  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app.domain.ledger import fold_positions  # noqa: E402
from app.domain.money import serialize  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.store import ledger as ledger_store  # noqa: E402

# Seeded by migration 012, and the only user this script may write for. Same rule
# as `try_agent_turn.py`: simulated or not, a portfolio-shaped tool result reaches
# an unpaid model tier, so there is one user and it is not configurable.
DEMO_USER = 1

DATA_FILE = REPO_ROOT / "fixtures" / "portfolio" / "demo_txns.jsonl"

# The loader writes `csv`, because that is what this is. `manual` would assert
# that a person entered these by hand.
SOURCE = "csv"


def _host_url(env_name: str, settings_value: str, fallback: str) -> str:
    """Where to reach Postgres *from the host*, which is not what .env says.

    Same problem and same answer as `try_agent_turn.py` and
    `tests/contract/conftest.py`: inside compose `DATABASE_URL` names `postgres`,
    which does not resolve from a developer's shell.
    """
    from os import environ
    from urllib.parse import urlsplit

    override = environ.get(env_name)
    if override:
        return override
    if urlsplit(settings_value).hostname in ("postgres", "redis"):
        return fallback
    return settings_value


def load_rows(path: Path) -> list[dict[str, Any]]:
    """Every transaction line, with the header line skipped.

    The header is identified by `_fixture`, the same marker
    `fixtures/providers/gemini/*.json` use, so a reader meeting either file finds
    the same convention.
    """
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        record = json.loads(line)
        if "_fixture" in record:
            continue
        missing = {"external_id", "instrument", "kind", "trade_date", "quantity"} - set(record)
        if missing:
            raise SystemExit(f"{path.name}:{lineno} is missing {sorted(missing)}")
        rows.append(record)
    return rows


async def resolve_instruments(conn: AsyncConnection, symbols: set[str]) -> dict[str, int]:
    """Symbol -> instrument id, refusing rather than skipping an unknown symbol.

    A symbol with no row would otherwise be silently dropped and the portfolio
    would come out smaller than the file says, which is the same
    absence-read-as-zero failure `fold_positions` refuses transactions over.
    """
    cur = await conn.execute(
        "SELECT id, display_symbol FROM instrument WHERE display_symbol = ANY(%s)",
        (sorted(symbols),),
    )
    found = {row["display_symbol"]: row["id"] for row in await cur.fetchall()}
    unknown = symbols - set(found)
    if unknown:
        raise SystemExit(
            f"no instrument row for {sorted(unknown)}. Migration 013 seeds AAPL and "
            "BTCUSDT; a wider demo portfolio needs instrument and instrument_alias "
            "rows first"
        )
    return found


async def insert_txns(
    conn: AsyncConnection, rows: list[dict[str, Any]], ids: dict[str, int]
) -> int:
    """Insert what is not already there. Returns how many rows were new."""
    inserted = 0
    for record in rows:
        cur = await conn.execute(
            """
            INSERT INTO txn (user_id, instrument_id, kind, trade_date, quantity, price,
                             fee, currency, split_ratio, source, external_id, note)
            VALUES (%(user_id)s, %(instrument_id)s, %(kind)s, %(trade_date)s, %(quantity)s,
                    %(price)s, %(fee)s, %(currency)s, %(split_ratio)s, %(source)s,
                    %(external_id)s, %(note)s)
            ON CONFLICT (user_id, source, external_id) DO NOTHING
            RETURNING id
            """,
            {
                "user_id": DEMO_USER,
                "instrument_id": ids[record["instrument"]],
                "kind": record["kind"],
                "trade_date": record["trade_date"],
                "quantity": Decimal(record["quantity"]),
                "price": None if record.get("price") is None else Decimal(record["price"]),
                "fee": Decimal(record.get("fee") or 0),
                "currency": record.get("currency", "USD"),
                "split_ratio": (
                    None
                    if record.get("split_ratio") is None
                    else Decimal(record["split_ratio"])
                ),
                "source": SOURCE,
                "external_id": record["external_id"],
                "note": record.get("note"),
            },
        )
        if await cur.fetchone() is not None:
            inserted += 1
    return inserted


async def ensure_watchlist(conn: AsyncConnection, instrument_ids: set[int]) -> int:
    """A `position` tier row per held instrument. See the module docstring.

    Upgrades an existing `watchlist` or `benchmark` row rather than leaving it:
    Block 02 says holding something implies tier `position` and that the tier is
    never automatically downgraded. This is the promotion half only.
    """
    promoted = 0
    for instrument_id in sorted(instrument_ids):
        cur = await conn.execute(
            """
            INSERT INTO watchlist (user_id, instrument_id, tier)
            VALUES (%s, %s, 'position')
            ON CONFLICT (user_id, instrument_id) DO UPDATE SET tier = 'position'
            WHERE watchlist.tier <> 'position'
            RETURNING instrument_id
            """,
            (DEMO_USER, instrument_id),
        )
        if await cur.fetchone() is not None:
            promoted += 1
    return promoted


async def report(conn: AsyncConnection) -> None:
    """Fold what is in the table and print it, so the script proves its own work.

    Reads back through `store/ledger` and `domain/ledger` rather than summing the
    file it just wrote. A script that reported its own input would pass while the
    rows were rejected by a CHECK constraint.
    """
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    txns = await ledger_store.txns_for(conn, user_id=DEMO_USER, as_of=today)
    positions = fold_positions(txns, today)

    print(f"\n{len(txns)} transaction(s) in the ledger, folding to {len(positions)} position(s):")
    for instrument_id in sorted(positions):
        position = positions[instrument_id]
        print(
            f"  instrument {instrument_id}: "
            f"qty {serialize(position.quantity)} "
            f"@ avg {serialize(position.avg_cost)} "
            f"= cost {serialize(position.cost_basis)}  "
            f"realized {serialize(position.realized_pnl)}  "
            f"fees {serialize(position.total_fees)}"
        )
    print("\nNo prices here: valuing this needs Redis and is what get_positions does.")


async def seed(*, show_only: bool) -> int:
    settings = get_settings()
    conn = await AsyncConnection.connect(
        _host_url(
            "TEST_DATABASE_URL", settings.database_url, "postgresql://fin:fin@localhost:5432/fin"
        ),
        row_factory=dict_row,
        autocommit=False,
    )
    try:
        if show_only:
            await report(conn)
            return 0

        rows = load_rows(DATA_FILE)
        ids = await resolve_instruments(conn, {r["instrument"] for r in rows})
        inserted = await insert_txns(conn, rows, ids)
        promoted = await ensure_watchlist(conn, set(ids.values()))
        await conn.commit()

        print(f"{len(rows)} row(s) in {DATA_FILE.name}: {inserted} inserted, "
              f"{len(rows) - inserted} already present")
        print(f"{promoted} watchlist row(s) set to tier 'position'")
        await report(conn)
        return 0
    finally:
        await conn.close()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--show",
        action="store_true",
        help="fold and print what is already in the ledger, writing nothing",
    )
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        # psycopg3's async path cannot run on the Proactor loop.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(seed(show_only=args.show))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
