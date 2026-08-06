"""001_domains -- the five precision-anchoring DOMAINs.

Design doc: Block 02 section 1.

DOMAINs anchor precision and carry no business CHECK (currency_code is the one
exception, and what it constrains is format, not business). A NOT NULL inside a
DOMAIN is a trap -- it breaks when a LEFT JOIN produces NULL -- so NOT NULL is
always written on the column.

What DOMAINs actually solve is not tidiness but the silence of precision
errors: numeric(10,2) holding 0.00000001 BTC is silently rounded to 0.00 by
Postgres, with no error, and every test still passes because the tests use 100
shares of AAPL.

Verification result (this was an open question in the design doc, to be settled
immediately after the first migration): psycopg3 is fine. Postgres reports the
*base type* OID for a DOMAIN column in the RowDescription, so the driver never
sees the DOMAIN at all and numeric always comes back as Decimal.

But the check caught a different, worse problem. The design doc named the
fiat-money DOMAIN `money`, which collides with the built-in pg_catalog.money.
CREATE DOMAIN money succeeds -- it lands in public -- but pg_catalog is
implicitly first in search_path, so every `fee money` column silently got the
built-in type instead: fixed-point with precision determined by lc_monetary,
rendering as '$0.99', reading back as str. No warning at any step.

For a project whose first rule is "no float for money", that is the worst
possible silent substitution. Hence the rename to `amt`. The guard against a
future recurrence is in tests/contract/test_domain_decimal.py --
test_no_domain_is_shadowed_by_pg_catalog, which checks for the next `money`
rather than just this one.

Revision ID: 001_domains
Revises:
"""

from __future__ import annotations

from alembic import op

revision = "001_domains"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE DOMAIN qty   AS numeric(38,18)")
    op.execute("CREATE DOMAIN px    AS numeric(38,18)")
    # Formerly named `money`; see the module docstring for why it is not.
    op.execute("CREATE DOMAIN amt   AS numeric(20,4)")
    op.execute("CREATE DOMAIN ratio AS numeric(12,8)")
    op.execute("CREATE DOMAIN currency_code AS char(3) CHECK (VALUE ~ '^[A-Z]{3}$')")


def downgrade() -> None:
    for name in ("currency_code", "ratio", "amt", "px", "qty"):
        op.execute(f"DROP DOMAIN IF EXISTS {name}")
