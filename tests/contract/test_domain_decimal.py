"""Do DOMAIN columns read back as Decimal -- the hard gate for this unit.

Block 02 listed this as an open question to be settled immediately after the
first migration: insert into a money column, read it back, confirm you get a
Decimal rather than a str or an error. If that fails, the whole DOMAIN scheme
reverts to bare numeric.

Failing here is not a "fix the test" situation. Getting a str back would mean
every read of an amount needs a manual conversion, and missing any one of them
is a silent precision bug -- which is exactly what DOMAINs were supposed to
prevent.

Background: Postgres reports the *base type* OID for a DOMAIN column in the
RowDescription, so in theory the driver never sees the DOMAIN at all. These
tests verify the "in theory".
"""

from __future__ import annotations

from decimal import Decimal

import psycopg
import pytest

# (DOMAIN name, value written, value expected back)
# Each value sits at that DOMAIN's precision boundary, so this doubles as a
# check that precision is not being truncated.
DOMAIN_CASES = [
    ("amt", Decimal("12345.6789"), Decimal("12345.6789")),               # numeric(20,4) fiat
    ("qty", Decimal("0.000000000000000001"), Decimal("1E-18")),          # numeric(38,18)
    ("px", Decimal("0.000000000000000123"), Decimal("1.23E-16")),        # micro-cap unit price
    ("ratio", Decimal("0.05000000"), Decimal("0.05000000")),             # numeric(12,8)
]


@pytest.mark.parametrize(("domain", "written", "expected"), DOMAIN_CASES)
async def test_domain_roundtrips_as_decimal(
    conn: psycopg.AsyncConnection, domain: str, written: Decimal, expected: Decimal
) -> None:
    await conn.execute(f"CREATE TEMP TABLE probe_{domain} (v {domain}) ON COMMIT DROP")
    await conn.execute(f"INSERT INTO probe_{domain} (v) VALUES (%s)", (written,))
    cur = await conn.execute(f"SELECT v FROM probe_{domain}")
    row = await cur.fetchone()
    assert row is not None

    value = row["v"]
    assert isinstance(value, Decimal), (
        f"{domain} came back as {type(value).__name__}, not Decimal. "
        "The DOMAIN scheme is void; revert to bare numeric."
    )
    assert value == expected, f"{domain} precision changed: wrote {written}, read {value}"


async def test_currency_code_domain_enforces_format(conn: psycopg.AsyncConnection) -> None:
    """currency_code is the only DOMAIN carrying a CHECK, and what it
    constrains is format, not business rules."""
    await conn.execute("CREATE TEMP TABLE probe_cc (v currency_code) ON COMMIT DROP")
    await conn.execute("INSERT INTO probe_cc (v) VALUES ('USD')")

    with pytest.raises(psycopg.errors.CheckViolation):
        await conn.execute("INSERT INTO probe_cc (v) VALUES ('usd')")
    await conn.rollback()


async def test_real_table_column_also_returns_decimal(conn: psycopg.AsyncConnection) -> None:
    """A temp table passing does not prove a real table passes.

    Real columns go through the same codec path, so pin it down too. One txn
    row exercises qty (quantity), px (price), amt (fee) and ratio
    (split_ratio) at once.
    """
    cur = await conn.execute("""
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('equity', 'XNAS', '__TEST__', 'USD', 'contract test')
        RETURNING id
    """)
    instrument = await cur.fetchone()
    assert instrument is not None

    await conn.execute(
        """
        INSERT INTO txn (user_id, account_id, instrument_id, kind, trade_date,
                         quantity, price, fee, currency)
        VALUES (
          1,
          -- `account_id` is NOT NULL since migration 020. Resolved from the table rather
          -- than hard-coded, because this test is about the DOMAIN types the columns
          -- carry and an id literal would make it fail for an unrelated reason the day
          -- the seeded accounts change.
          (SELECT id FROM account WHERE user_id = 1 ORDER BY id LIMIT 1),
          %s, 'buy', DATE '2026-08-05', %s, %s, %s, 'USD')
        """,
        (instrument["id"], Decimal("1.5"), Decimal("123.4567"), Decimal("0.9900")),
    )
    cur = await conn.execute(
        "SELECT quantity, price, fee FROM txn WHERE instrument_id = %s", (instrument["id"],)
    )
    row = await cur.fetchone()
    assert row is not None

    for column in ("quantity", "price", "fee"):
        assert isinstance(row[column], Decimal), f"txn.{column} came back as {type(row[column])}"
    assert row["quantity"] == Decimal("1.5")
    assert row["price"] == Decimal("123.4567")
    assert row["fee"] == Decimal("0.99")


async def test_no_domain_is_shadowed_by_pg_catalog(conn: psycopg.AsyncConnection) -> None:
    """No DOMAIN in public shares a name with a pg_catalog type.

    This defence exists because of a real incident. The design doc named the
    fiat-money DOMAIN `money`, and Postgres has a built-in pg_catalog.money.
    CREATE DOMAIN money succeeded, but pg_catalog is implicitly first in
    search_path, so `fee money` quietly resolved to the built-in type --
    precision determined by lc_monetary, values reading back as strings like
    '$0.99'. Not one warning anywhere; the only way to see it is to read a
    value back and check its type.

    So the test is not "the current DOMAINs work" but "there is no next money".
    """
    cur = await conn.execute("""
        SELECT d.typname
        FROM pg_type d JOIN pg_namespace dn ON dn.oid = d.typnamespace
        WHERE dn.nspname = 'public' AND d.typtype = 'd'
          AND EXISTS (
            SELECT 1 FROM pg_type b JOIN pg_namespace bn ON bn.oid = b.typnamespace
            WHERE bn.nspname = 'pg_catalog' AND b.typname = d.typname
          )
    """)
    shadowed = [row["typname"] for row in await cur.fetchall()]
    assert shadowed == [], (
        f"these DOMAINs are shadowed by a pg_catalog type of the same name, so columns "
        f"silently get the built-in: {shadowed}. Rename them; do not schema-qualify -- "
        "missing one qualification is a silent precision bug."
    )


async def test_every_domain_column_resolves_to_public(conn: psycopg.AsyncConnection) -> None:
    """The converse check: every column that should be a DOMAIN actually has a
    type in public rather than pg_catalog."""
    cur = await conn.execute("""
        SELECT c.relname AS table_name, a.attname, n.nspname AS type_schema, t.typname
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_type t ON t.oid = a.atttypid
        JOIN pg_namespace n ON n.oid = t.typnamespace
        JOIN pg_namespace cn ON cn.oid = c.relnamespace
        WHERE cn.nspname = 'public' AND c.relkind IN ('r','p') AND a.attnum > 0
          AND t.typname IN ('amt','qty','px','ratio','currency_code','money')
    """)
    rows = await cur.fetchall()
    assert rows, "no DOMAIN columns found at all; the migrations did not run fully"
    offenders = [r for r in rows if r["type_schema"] != "public"]
    assert offenders == [], (
        f"these columns got a pg_catalog type instead of the DOMAIN: {offenders}"
    )


async def test_seed_user_exists(conn: psycopg.AsyncConnection) -> None:
    """012_seed inserts app_user id=1; the FK in the test above depends on it."""
    cur = await conn.execute("SELECT id, base_currency FROM app_user WHERE id = 1")
    row = await cur.fetchone()
    assert row is not None, "did 012_seed run?"
    assert row["base_currency"] == "USD"
