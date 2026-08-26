"""Load the simulated demo portfolio into `txn`. The first writer that table has had.

    uv run python scripts/seed_demo_portfolio.py
    uv run python scripts/seed_demo_portfolio.py --show      # read it back, write nothing
    uv run python scripts/seed_demo_portfolio.py --file mine.jsonl   # a different ledger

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

There is deliberately no `--reset` and no `--reverse`, and since Unit 42 that is a
choice about a development script rather than a consequence of the fold. It used to
be the latter: retracting demo data the invariant-respecting way means writing
reversing transactions, `fold_positions` refused to fold those, and offering a flag
whose output the reader could not process would have been worse than offering
nothing. Corrections fold now -- the pair is removed -- so the flag would work. It
is still not here, because `POST /v1/txn/reverse` is the thing a person should reach
for and a bulk retraction from a script is how a demo ledger gets half-retracted at
2am. To start over, `docker compose down -v`.

`--file` takes a different ledger, defaulting to the fixture below. The loader's
own idempotency is `UNIQUE (user_id, source, external_id)`, so two files sharing an
`external_id` collide by design -- which is the right answer, since the id is the
claim that these are the same entry.

## It deliberately does not touch the watchlist, and that was learned the hard way

The first version promoted every held instrument to `watchlist.tier = 'position'`,
on Block 02's rule that holding something implies tier `position` and that the
application layer -- not a trigger -- keeps them in step.

Running it broke five alert contract tests, and the cause is worth writing down
because nothing about it is visible from here: **`alert_rule` has no
`instrument_id`.** Rules are stored per user and fan out over every T1 watchlist
instrument. So putting AAPL on the watchlist made the seeded `btc-drawdown-dev`
rule start evaluating AAPL -- and AAPL has no reference price, because only
instrument 2 got a seeded `daily_bar` and `ingest_poll` does not exist. The result
is a rule permanently reporting INSUFFICIENT_DATA for an instrument nobody asked
it to watch.

Block 02 also says outright that tier is subscription *intent* while a holding is
a *fact*, and that the two are allowed to disagree; what it forbids is automatic
**downgrade**. Not promoting is not a downgrade.

Nothing in this unit needs it either: `get_positions` reads the ledger, not the
watchlist. When the board does need held instruments listed, the promotion belongs
in whatever records a transaction -- where Block 02 puts it -- with the fan-out
consequence above decided on purpose rather than discovered.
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

from app.domain.ledger import fold_positions, merge_positions  # noqa: E402
from app.domain.money import serialize  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.store import ledger as ledger_store  # noqa: E402

# Seeded by migration 012, and the only user this script may write for. Same rule
# as `try_agent_turn.py`: simulated or not, a portfolio-shaped tool result reaches
# an unpaid model tier, so there is one user and it is not configurable.
DEMO_USER = 1

# The default, not the only one: `--file` overrides it. A module-level constant
# rather than an argparse default so that `seed()` can be called from a test without
# going through the parser.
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
        missing = {
            "external_id",
            "account",
            "instrument",
            "kind",
            "trade_date",
            "quantity",
        } - set(record)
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


async def resolve_accounts(conn: AsyncConnection, names: set[str]) -> dict[str, int]:
    """Account name -> id, refusing rather than skipping an unknown name.

    Same refusal as `resolve_instruments`, for the same reason: `txn.account_id` is NOT
    NULL, so an unresolved name cannot be written as an absence -- it would either fail
    the constraint or, if this quietly picked a default, file a transaction into an
    account it did not happen in. A holding attributed to the wrong account is a wrong
    answer under every scope but the combined one.
    """
    cur = await conn.execute(
        "SELECT id, name FROM account WHERE user_id = %s AND name = ANY(%s)",
        (DEMO_USER, sorted(names)),
    )
    found = {row["name"]: row["id"] for row in await cur.fetchall()}
    unknown = names - set(found)
    if unknown:
        raise SystemExit(
            f"no account row for {sorted(unknown)}. Migration 020 creates "
            "'Main brokerage', 'Retirement' and 'Crypto exchange'"
        )
    return found


async def insert_txns(
    conn: AsyncConnection,
    rows: list[dict[str, Any]],
    ids: dict[str, int],
    accounts: dict[str, int],
) -> int:
    """Insert what is not already there. Returns how many rows were new."""
    inserted = 0
    for record in rows:
        cur = await conn.execute(
            """
            INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                             quantity, price, fee, currency, split_ratio, source,
                             external_id, note)
            VALUES (%(user_id)s, %(account_id)s, %(instrument_id)s, %(kind)s,
                    %(trade_date)s, %(quantity)s, %(price)s, %(fee)s, %(currency)s,
                    %(split_ratio)s, %(source)s, %(external_id)s, %(note)s)
            ON CONFLICT (user_id, source, external_id) DO NOTHING
            RETURNING id
            """,
            {
                "user_id": DEMO_USER,
                "account_id": accounts[record["account"]],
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


async def report(conn: AsyncConnection) -> None:
    """Fold what is in the table and print it, so the script proves its own work.

    Reads back through `store/ledger` and `domain/ledger` rather than summing the
    file it just wrote. A script that reported its own input would pass while the
    rows were rejected by a CHECK constraint.

    ## It folds per account and sums, and the flat fold was not merely less accurate

    This used to read the whole ledger as one sequence and fold it once, which stopped
    being right the moment a second account held the same instrument. Not subtly: a
    split is an event on the *instrument*, so every account holding it carries its own
    split row -- and one running position meeting both of them applies the 4:1 twice.
    AAPL came out at 1584 shares against a true 396, with the average cost at a quarter
    of the real one, so every figure was internally consistent and the position was four
    times too large.

    That is what a development script reporting a different number from the endpoint
    costs: the reader has to choose between "the seed is broken" and "the API is broken",
    and neither was.
    """
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    by_account = await ledger_store.txns_by_account(conn, user_id=DEMO_USER, as_of=today)
    positions = merge_positions(
        fold_positions(txns, today) for txns in by_account.values()
    )
    count = sum(len(txns) for txns in by_account.values())

    print()
    print(
        f"{count} transaction(s) across {len(by_account)} account(s), "
        f"folding to {len(positions)} position(s):"
    )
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


async def seed(*, show_only: bool, data_file: Path = DATA_FILE) -> int:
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

        if not data_file.exists():
            # Loudly, and naming the path as given rather than as resolved: a typo in a
            # `--file` argument is the likeliest way to reach this, and the resolved
            # absolute path is the one thing that does not help find it.
            raise SystemExit(f"no such ledger file: {data_file}")

        rows = load_rows(data_file)
        ids = await resolve_instruments(conn, {r["instrument"] for r in rows})
        accounts = await resolve_accounts(conn, {r["account"] for r in rows})
        inserted = await insert_txns(conn, rows, ids, accounts)
        await conn.commit()

        print(f"{len(rows)} row(s) in {data_file.name}: {inserted} inserted, "
              f"{len(rows) - inserted} already present")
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
    ap.add_argument(
        "--file",
        type=Path,
        default=DATA_FILE,
        metavar="PATH",
        help=f"the JSONL ledger to load (default: {DATA_FILE.name})",
    )
    args = ap.parse_args(argv)

    if sys.platform == "win32":
        # psycopg3's async path cannot run on the Proactor loop.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(seed(show_only=args.show, data_file=args.file))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
