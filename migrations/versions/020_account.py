"""020_account -- the account dimension, and `txn.account_id`.

Until now a transaction belonged to a user and to nothing else. That was the reason
FRONTEND_BRIEF.md section 7's scope switcher stayed unbuilt: a control offering one
option is a control that lies about the shape of the data behind it.

## Why `account_id` is NOT NULL, and why backfilling it is not a correction

ARCHITECTURE.md's data-model rule is that `txn` is append-only -- corrections are
written as reversing records and rows are never `UPDATE`d or `DELETE`d. That rule
governs the running application: it exists so that a mistaken trade leaves a trail
instead of being edited into a different history.

A schema migration adding a column and giving the existing rows a value is not that.
Nothing about any transaction's economics changes here; every quantity, price, fee
and date is untouched. What changes is that rows which previously belonged to no
account now belong to one, which is the only way to introduce a required attribute
to a table that already has rows.

The alternative was a nullable column, and it is worse. `NULL` would have to mean
"attributed to no account", and then every per-account read silently excludes those
rows while the combined read includes them -- a holding that appears in the total and
in none of the parts. That is missing-treated-as-a-category, and this codebase spends
its gates on not doing that. `NOT NULL` makes "which account" answerable for every
row, which is what a scope switcher has to be able to rely on.

## The backfill distributes rather than dumping

A single default account would satisfy the constraint and demonstrate nothing: every
scope would be either the whole portfolio or empty, and `merge_positions` -- the fold
that has to run per account and sum -- would never see a second account. So the demo
user's rows are distributed by instrument across the three accounts created here,
which is reference data for a development fixture and is the same thing 012, 013, 016
and 019 already do.

It is keyed on `instrument_alias`-free grounds: `display_symbol`, resolved in the
statement, so a database whose demo instruments were never seeded simply matches
nothing rather than failing.

## `base_currency` on an account is not the user's

`app_user.base_currency` is what a portfolio is *reported* in. An account's currency
is what it is *denominated* in -- an exchange account settling in USDT and an ISA in
GBP are facts about the accounts, not about the reader. They are deliberately separate
columns and this migration does not make one derive from the other, because the first
time they are conflated is the first time a report is wrong in a way that looks right.

Revision ID: 020_account
Revises: 019_seed_demo_instruments
"""

from __future__ import annotations

from alembic import op

revision = "020_account"
down_revision = "019_seed_demo_instruments"
branch_labels = None
depends_on = None


# The demo user, as 012 seeded it. Same constant as `scripts/seed_demo_portfolio.py`.
DEMO_USER = 1

# Explicit ids plus `setval`, the convention 013 and 019 established, so a fixture
# can name an account by id if it ever needs to.
ACCOUNTS = (
    (1, "Main brokerage", "brokerage", "USD"),
    (2, "Retirement", "retirement", "USD"),
    (3, "Crypto exchange", "exchange", "USD"),
)

# Which account each demo instrument's existing rows belong to. Only the crypto
# venue is a real-world distinction; the equity split between taxable and retirement
# is what makes a second account non-empty, and AAPL deliberately appears in both
# once `fixtures/portfolio/demo_txns.jsonl` adds its retirement tranche -- that is
# the case where folding per account and summing differs from re-folding the lot.
BY_SYMBOL = {
    "Main brokerage": ("AAPL", "NVDA", "XOM", "KO"),
    "Retirement": ("MSFT", "JPM"),
    "Crypto exchange": ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BTCEUR"),
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE account (
          id             bigserial PRIMARY KEY,
          user_id        int  NOT NULL REFERENCES app_user(id),
          name           text NOT NULL,
          kind           text NOT NULL CHECK (kind IN
                           ('brokerage','retirement','exchange','manual')),
          base_currency  currency_code NOT NULL,
          is_active      boolean NOT NULL DEFAULT true,
          created_at     timestamptz NOT NULL DEFAULT now(),

          -- Two accounts with one name is a scope switcher a person cannot use.
          UNIQUE (user_id, name)
        )
    """)
    op.execute("CREATE INDEX ON account (user_id) WHERE is_active")
    op.execute("""
        COMMENT ON COLUMN account.base_currency IS
          'What this account is denominated in. NOT what the portfolio is reported '
          'in -- that is app_user.base_currency. Conflating them is how a '
          'multi-currency report becomes wrong in a way that looks right.'
    """)

    for account_id, name, kind, currency in ACCOUNTS:
        op.execute(
            "INSERT INTO account (id, user_id, name, kind, base_currency) "
            f"VALUES ({account_id}, {DEMO_USER}, '{name}', '{kind}', '{currency}')"
        )
    op.execute("SELECT setval('account_id_seq', (SELECT max(id) FROM account))")

    # Nullable first, because the table already has rows and there is nothing to
    # default them to that would be true.
    op.execute("ALTER TABLE txn ADD COLUMN account_id bigint REFERENCES account(id)")

    for name, symbols in BY_SYMBOL.items():
        listed = ", ".join(f"'{s}'" for s in symbols)
        op.execute(f"""
            UPDATE txn SET account_id = (
                     SELECT id FROM account
                     WHERE user_id = {DEMO_USER} AND name = '{name}')
            WHERE user_id = {DEMO_USER}
              AND instrument_id IN (
                    SELECT id FROM instrument WHERE display_symbol IN ({listed}))
        """)

    # Anything the distribution did not reach -- a row for another user, or an
    # instrument not in the demo set -- lands in that user's first account. Named
    # rather than left NULL, because the constraint below is the point of all this.
    op.execute("""
        UPDATE txn SET account_id = (
                 SELECT id FROM account a
                 WHERE a.user_id = txn.user_id
                 ORDER BY a.id LIMIT 1)
        WHERE account_id IS NULL
    """)

    # A user with transactions and no account would leave rows NULL and the
    # constraint would fail here rather than in a read three weeks later. That is
    # the right place for it to fail.
    op.execute("ALTER TABLE txn ALTER COLUMN account_id SET NOT NULL")
    op.execute("CREATE INDEX ON txn (user_id, account_id, trade_date)")
    op.execute("""
        COMMENT ON COLUMN txn.account_id IS
          'Which account this transaction happened in. Required: a NULL would mean '
          'a holding that appears in the portfolio total and in none of its parts.'
    """)


def downgrade() -> None:
    # Dropping the column is not a `txn` deletion: no row goes away and no economic
    # field is touched. `account` itself is not append-only, so it drops outright.
    op.execute("DROP INDEX IF EXISTS txn_user_id_account_id_trade_date_idx")
    op.execute("ALTER TABLE txn DROP COLUMN IF EXISTS account_id")
    op.execute("DROP TABLE IF EXISTS account CASCADE")
