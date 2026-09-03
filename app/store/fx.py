"""`fx_rate` access. The reads existed first and answered nothing; Unit 11 adds
the writer.

The module was written before its data on purpose. Without it `services/portfolio`
would have had no rate table to consult and the natural shortcut is to assume the
base currency -- which values an HKD position as though it were dollars, wrong by
roughly a factor of eight, in a number with nothing downstream to question it. An
empty table makes `value_positions` refuse the row and say why, which is the
behaviour we want the day a foreign holding appears, not the day after.

`rate_date` is what makes this table worth having: a period P&L must convert with
the rate *of the period*, not today's rate. `latest` below is deliberately only
for valuing right now, and its docstring says so, because reaching for it inside a
historical calculation is the single easiest mistake to make in a multi-currency
portfolio.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from psycopg import AsyncConnection

from app.domain.valuation import FX_SOURCES, FxConversion, FxTable


@dataclass(frozen=True, slots=True)
class FxRate:
    """`rate` units of `quote` per one unit of `base`, on `rate_date`.

    The direction is the whole content of this docstring. Both readers below key
    on (base, quote) and valuation asks for
    (instrument currency, portfolio currency), so a EUR holding in a USD
    portfolio needs base='EUR'. Storing the reciprocal does not fail -- the
    lookup simply misses, the row is refused for "no EUR/USD rate", and that is
    indistinguishable from an empty table.
    """

    base: str
    quote: str
    rate_date: date
    rate: Decimal
    src: str
    as_of: datetime


_UPSERT = """
INSERT INTO fx_rate (base, quote, rate_date, rate, src, as_of)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (base, quote, rate_date, src) DO UPDATE SET
    rate  = EXCLUDED.rate,
    src   = EXCLUDED.src,
    as_of = EXCLUDED.as_of
"""


async def upsert_rates(conn: AsyncConnection, rates: Sequence[FxRate]) -> int:
    """Write rates, replacing anything stored for the same pair, date **and source**.

    A published daily rate for a past date does not change, so re-polling a
    window is free and the overwrite is what makes the poller idempotent.

    The conflict target moved with migration 031's primary key, and that is the point of
    the migration rather than a consequence of it: on the narrower key a second provider
    publishing the same Tuesday **overwrote** the first, so the table could only ever hold
    one opinion and the `src` column recorded whichever poll ran last.
    """
    if not rates:
        return 0
    await conn.cursor().executemany(
        _UPSERT,
        [(r.base, r.quote, r.rate_date, r.rate, r.src, r.as_of) for r in rates],
    )
    return len(rates)


async def latest(conn: AsyncConnection) -> FxTable:
    """The most recent rate for each currency pair. **For valuing now, only.**

    Not for a historical calculation. `get_period_pnl` needs `on_date` below --
    converting a three-month-old Hong Kong gain at today's rate is wrong, and it is
    wrong quietly, because the number it produces is plausible.

    `DISTINCT ON` with a matching `ORDER BY` uses the primary key's leading
    columns, so this stays a small index scan as the table grows.

    The `array_position` term is not decoration. Since migration 031 one pair and date may
    have two rows, and `rate_date DESC` alone leaves the choice between them to whichever
    Postgres reaches first -- `domain/valuation.FX_SOURCES` is what makes it a decision. An
    unlisted source gives NULL, which sorts last ascending, so an unrecognised writer loses
    to every declared one; `src` breaks the remaining tie so two runs agree.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (base, quote) base, quote, rate, rate_date, src
        FROM fx_rate
        ORDER BY base, quote, rate_date DESC, array_position(%s::text[], src), src
        """,
        (list(FX_SOURCES),),
    )
    return FxTable(
        {
            (row["base"], row["quote"]): FxConversion(
                rate=row["rate"], rate_date=row["rate_date"], src=row["src"]
            )
            for row in await cur.fetchall()
        }
    )


async def rates_between(
    conn: AsyncConnection, start: date, end: date
) -> dict[tuple[str, str], dict[date, Decimal]]:
    """Every published rate in [start, end], as pair -> day -> rate.

    One query for a window rather than `on_date` per day: a year-long series would
    otherwise be 365 round trips for data that fits in one result set. The caller carries
    a rate forward across weekends itself -- `domain/series._as_of` -- because that bound
    is a domain decision and this is a read.

    A pair with no row in the window is **absent**, not empty: "no rate was published" and
    "the rate was zero" are different facts, and the caller's day is withheld for the
    first. Note the window a caller asks for should start earlier than the series does, or
    the first days have nothing to carry forward from.

    `DISTINCT ON` rather than letting the dict below overwrite. Since migration 031 a pair
    and date may have two rows, and a loop keyed by `(pair, date)` keeps whichever arrived
    **last** -- the same answer as row order, reached through a data structure instead of a
    query, where it is harder to see. One row per day, chosen by `FX_SOURCES`, so this read
    and `on_date` cannot disagree about the same Tuesday.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (base, quote, rate_date) base, quote, rate, rate_date
        FROM fx_rate
        WHERE rate_date BETWEEN %s AND %s
        ORDER BY base, quote, rate_date, array_position(%s::text[], src), src
        """,
        (start, end, list(FX_SOURCES)),
    )
    out: dict[tuple[str, str], dict[date, Decimal]] = {}
    for row in await cur.fetchall():
        out.setdefault((row["base"], row["quote"]), {})[row["rate_date"]] = row["rate"]
    return out


async def on_date(conn: AsyncConnection, rate_date: date) -> FxTable:
    """Each pair's rate as at `rate_date`, or the most recent one before it.

    Not the rate *on* that exact date: a weekend or a holiday has no row, and
    demanding an exact match would make every Saturday's P&L uncomputable. Walking
    back to the last published rate is what a bank does.

    Has no caller yet -- `get_period_pnl` waits on daily bars. It is here beside
    `latest` so the choice between them is visible at the point where someone picks
    one, rather than being a function that has to be written under deadline by
    whoever discovers that `latest` gave the wrong answer.

    The source ordering is `latest`'s, and has to be: this is the read that dates a
    historical conversion, so it is the one where a rate chosen by row order would be wrong
    quietly. See `domain/valuation.FX_SOURCES`.
    """
    cur = await conn.execute(
        """
        SELECT DISTINCT ON (base, quote) base, quote, rate, rate_date, src
        FROM fx_rate
        WHERE rate_date <= %s
        ORDER BY base, quote, rate_date DESC, array_position(%s::text[], src), src
        """,
        (rate_date, list(FX_SOURCES)),
    )
    return FxTable(
        {
            (row["base"], row["quote"]): FxConversion(
                rate=row["rate"], rate_date=row["rate_date"], src=row["src"]
            )
            for row in await cur.fetchall()
        }
    )
