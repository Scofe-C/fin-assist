"""Read the `txn` ledger. The first thing in the codebase that does.

`txn` has existed since migration 002 and has had no reader and no writer. This
is the reader; `scripts/seed_demo_portfolio.py` is the first writer.

One function, deliberately. There is no `insert_txn` here: the only thing writing
transactions today is a development script seeding simulated holdings, and giving
it a store function would put an append-only write path into the library before
anything in the product needs one. The tools are read-only by design and the API
has no write endpoint.
"""

from __future__ import annotations

from datetime import date

from psycopg import AsyncConnection

from app.domain.types import Txn


async def txns_for(conn: AsyncConnection, *, user_id: int, as_of: date) -> list[Txn]:
    """Every transaction up to and including `as_of`, in the order to fold them.

    ## The sort is load-bearing, and the id is not a tiebreaker for tidiness

    `ORDER BY trade_date, id`. `trade_date` is a `date`, so a buy and a sell on
    the same day are indistinguishable by it -- and folded the wrong way round,
    the sell realizes against a cost basis that does not exist yet, reporting the
    entire proceeds as profit rather than the gain. `id` is `bigserial`, so it
    orders by the sequence the rows were actually recorded in, which is the only
    ordering information the schema carries below a day.

    `created_at` would be the more obvious choice and is worse: it defaults to
    `now()`, so a CSV import of a year of history gives every row the same
    timestamp to microsecond precision, and the tie is then broken arbitrarily.

    ## `as_of` filters here as well as in `fold_positions`

    Not redundant. Filtering here keeps the read small; filtering there keeps the
    pure function answerable without trusting its caller. Neither can be removed
    without the other losing something.

    ## The rows that are refused are still returned

    `fee`, `transfer_in`, `transfer_out` and reversing rows have no folding rule
    and `fold_positions` raises on them. This function does not filter them out,
    and that is the point: a store that quietly dropped them would turn a loud
    "there is no rule for this" into a silently smaller position, which is the
    failure the refusal exists to prevent, reintroduced one layer down.
    """
    cur = await conn.execute(
        """
        SELECT instrument_id, kind, trade_date, quantity, price, fee, currency,
               split_ratio, reverses_txn_id
        FROM txn
        WHERE user_id = %s AND trade_date <= %s
        ORDER BY trade_date, id
        """,
        (user_id, as_of),
    )
    return [
        Txn(
            instrument_id=row["instrument_id"],
            kind=row["kind"],
            trade_date=row["trade_date"],
            quantity=row["quantity"],
            price=row["price"],
            fee=row["fee"],
            currency=row["currency"],
            split_ratio=row["split_ratio"],
            is_reversal=row["reverses_txn_id"] is not None,
        )
        for row in await cur.fetchall()
    ]
