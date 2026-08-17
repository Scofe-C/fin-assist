"""Read `fx_rate`. Currently returns nothing, and that is the honest answer.

`fx_rate` has zero rows and no writer: Frankfurter is the designed source and
`ingest_poll` does not exist. So every call here comes back empty today.

The module exists anyway rather than being deferred, because the alternative is
worse than an empty read. Without it `services/portfolio` would have no rate table
to consult and the natural shortcut is to assume the base currency -- which values
an HKD position as though it were dollars, wrong by roughly a factor of eight, in
a number with nothing downstream to question it. An empty table makes
`value_positions` refuse the row and say why, which is the behaviour we want the
day a foreign holding appears, not the day after.

`rate_date` is what makes this table worth having: a period P&L must convert with
the rate *of the period*, not today's rate. `latest` below is deliberately only
for valuing right now, and its docstring says so, because reaching for it inside a
historical calculation is the single easiest mistake to make in a multi-currency
portfolio.
"""

from __future__ import annotations

from datetime import date

from psycopg import AsyncConnection

from app.domain.valuation import FxTable


async def latest(conn: AsyncConnection) -> FxTable:
    """The most recent rate for each currency pair. **For valuing now, only.**

    Not for a historical calculation. `get_period_pnl` needs `on_date` below --
    converting a three-month-old Hong Kong gain at today's rate is wrong, and it is
    wrong quietly, because the number it produces is plausible.

    `DISTINCT ON` with a matching `ORDER BY` uses the primary key's leading
    columns, so this stays a small index scan as the table grows.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (base, quote) base, quote, rate
        FROM fx_rate
        ORDER BY base, quote, rate_date DESC
        """
    )
    return FxTable(
        {(row["base"], row["quote"]): row["rate"] for row in await cur.fetchall()}
    )


async def on_date(conn: AsyncConnection, rate_date: date) -> FxTable:
    """Each pair's rate as at `rate_date`, or the most recent one before it.

    Not the rate *on* that exact date: a weekend or a holiday has no row, and
    demanding an exact match would make every Saturday's P&L uncomputable. Walking
    back to the last published rate is what a bank does.

    Has no caller yet -- `get_period_pnl` waits on daily bars. It is here beside
    `latest` so the choice between them is visible at the point where someone picks
    one, rather than being a function that has to be written under deadline by
    whoever discovers that `latest` gave the wrong answer.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (base, quote) base, quote, rate
        FROM fx_rate
        WHERE rate_date <= %s
        ORDER BY base, quote, rate_date DESC
        """,
        (rate_date,),
    )
    return FxTable(
        {(row["base"], row["quote"]): row["rate"] for row in await cur.fetchall()}
    )
