"""Two providers, one Tuesday, and which rate a period P&L reads.

Migration 031 put `src` in `fx_rate`'s primary key so a second provider can coexist with
the first. The half that would have been a silent defect is what the three reads do with
the ambiguity that opens: `DISTINCT ON (base, quote)` ordered only by `rate_date DESC`
returns whichever row Postgres reaches first, and the figure it decides is the one
ARCHITECTURE calls the single easiest thing to get wrong in a multi-currency portfolio.

There is one FX provider today, so **none of this can be observed without writing a
second one's row**, which is exactly why it needs a test rather than a look. Everything
here runs inside the rolled-back `conn`.

The pair is deliberately not one the poller writes: a fabricated currency cannot collide
with a real rate, and a test that changed EUR/USD would be a test whose failure mode is a
wrong number on somebody's screen.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import psycopg
import pytest

from app.domain.valuation import FX_SOURCES
from app.store import fx as fx_store

pytestmark = pytest.mark.asyncio

DAY = date(2024, 3, 5)
PREFERRED = FX_SOURCES[0]
# Sorts before the preferred source alphabetically, so a read that fell back to `src`
# ascending -- or to no ordering at all -- would pick this one. That is the point: the
# assertion has to fail for the right reason.
OTHER = "aaa_other_provider"

PREFERRED_RATE = Decimal("1.1000")
OTHER_RATE = Decimal("9.9999")


async def _write_both(conn: psycopg.AsyncConnection, base: str, quote: str) -> None:
    """The same pair and day from two sources. Impossible before migration 031.

    Written in the order that would leave the wrong one winning a `LIMIT 1` and a
    dict-overwrite loop alike, so neither accident passes by luck.
    """
    await fx_store.upsert_rates(
        conn,
        [
            fx_store.FxRate(
                base=base,
                quote=quote,
                rate_date=DAY,
                rate=PREFERRED_RATE,
                src=PREFERRED,
                as_of=datetime(2024, 3, 5, 16, 0, tzinfo=UTC),
            ),
            fx_store.FxRate(
                base=base,
                quote=quote,
                rate_date=DAY,
                rate=OTHER_RATE,
                src=OTHER,
                # Later, so "the freshest fetch wins" would pick this one too.
                as_of=datetime(2024, 3, 5, 18, 0, tzinfo=UTC),
            ),
        ],
    )


async def test_two_sources_can_coexist_at_all(conn: psycopg.AsyncConnection):
    """The migration's whole purpose, and it fails loudly on the old key.

    On `PRIMARY KEY (base, quote, rate_date)` the second write was an `ON CONFLICT`
    update: the table held one opinion and `src` recorded whichever poll ran last, so a
    second provider silently replaced the first rather than being stored beside it.
    """
    await _write_both(conn, "AAA", "BBB")
    cur = await conn.execute(
        "SELECT src, rate FROM fx_rate WHERE base = 'AAA' AND quote = 'BBB' ORDER BY src"
    )
    rows = await cur.fetchall()
    assert [(r["src"], r["rate"]) for r in rows] == [
        (OTHER, OTHER_RATE),
        (PREFERRED, PREFERRED_RATE),
    ]


async def test_on_date_reads_the_preferred_source(conn: psycopg.AsyncConnection):
    """The read that dates a historical conversion, which is where a wrong rate is quiet.

    `OTHER` sorts first alphabetically and was written second with a later `as_of`, so
    both "no ordering" and "freshest wins" would return 9.9999 here.
    """
    await _write_both(conn, "AAA", "BBB")
    table = await fx_store.on_date(conn, DAY)
    conversion = table.rates[("AAA", "BBB")]
    assert conversion.rate == PREFERRED_RATE
    assert conversion.src == PREFERRED


async def test_latest_reads_the_same_source_on_date_does(conn: psycopg.AsyncConnection):
    """Two reads that disagreed about one Tuesday would be worse than either being wrong.

    One values now and one values a period, and a reader comparing the two would see a
    difference that no transaction explains.
    """
    await _write_both(conn, "AAA", "BBB")
    now_table = await fx_store.latest(conn)
    then_table = await fx_store.on_date(conn, DAY)
    assert now_table.rates[("AAA", "BBB")].rate == then_table.rates[("AAA", "BBB")].rate
    assert now_table.rates[("AAA", "BBB")].src == PREFERRED


async def test_the_window_read_agrees_too(conn: psycopg.AsyncConnection):
    """`rates_between` builds a dict keyed by (pair, day).

    Without `DISTINCT ON` the loop keeps whichever row arrives **last**, which is row
    order reached through a data structure instead of a query -- the same defect somewhere
    harder to see. This is the read `domain/series` folds a whole period through.
    """
    await _write_both(conn, "AAA", "BBB")
    window = await fx_store.rates_between(conn, date(2024, 3, 1), date(2024, 3, 31))
    assert window[("AAA", "BBB")] == {DAY: PREFERRED_RATE}


async def test_an_unrecognised_source_loses_to_a_declared_one(
    conn: psycopg.AsyncConnection,
):
    """A row somebody put in by hand must not outrank the poller.

    `array_position` answers NULL for a source not in `FX_SOURCES`, and NULL sorts last
    ascending -- so this is the behaviour that falls out, asserted rather than assumed,
    because the opposite would be just as easy to write and would silently prefer the
    unknown writer.
    """
    await _write_both(conn, "CCC", "DDD")
    assert OTHER not in FX_SOURCES
    assert (await fx_store.on_date(conn, DAY)).rates[("CCC", "DDD")].src == PREFERRED


async def test_a_single_source_is_unaffected(conn: psycopg.AsyncConnection):
    """The case that is true of every real row today.

    The ordering has to be invisible where there is nothing to order, or this change would
    have altered every existing conversion while looking like it added a tie-break.
    """
    await fx_store.upsert_rates(
        conn,
        [
            fx_store.FxRate(
                base="EEE",
                quote="FFF",
                rate_date=DAY,
                rate=PREFERRED_RATE,
                src=PREFERRED,
                as_of=datetime(2024, 3, 5, 16, 0, tzinfo=UTC),
            )
        ],
    )
    conversion = (await fx_store.on_date(conn, DAY)).rates[("EEE", "FFF")]
    assert conversion.rate == PREFERRED_RATE
    assert conversion.rate_date == DAY
    assert conversion.src == PREFERRED


async def test_re_polling_one_source_still_overwrites_it(conn: psycopg.AsyncConnection):
    """The property the narrower conflict target used to provide, kept.

    The poller re-fetches a window every night, so a published rate arriving twice must
    update rather than accumulate -- otherwise the table grows a row per poll and the
    tie-break starts deciding between a source and itself.
    """
    await _write_both(conn, "AAA", "BBB")
    await fx_store.upsert_rates(
        conn,
        [
            fx_store.FxRate(
                base="AAA",
                quote="BBB",
                rate_date=DAY,
                rate=Decimal("1.2000"),
                src=PREFERRED,
                as_of=datetime(2024, 3, 6, 16, 0, tzinfo=UTC),
            )
        ],
    )
    cur = await conn.execute(
        "SELECT count(*) AS n FROM fx_rate WHERE base = 'AAA' AND quote = 'BBB'"
    )
    row = await cur.fetchone()
    assert row is not None and row["n"] == 2
    assert (await fx_store.on_date(conn, DAY)).rates[("AAA", "BBB")].rate == Decimal("1.2000")
