"""002_ledger -- app_user, instrument, instrument_alias, watchlist, txn.

Design doc: Block 02 section 2.

txn is append-only: never UPDATEd, never DELETEd. A mistake is corrected by
inserting a reversing txn whose reverses_txn_id points at the original.

UNIQUE (user_id, source, external_id) gives broker-sync idempotency for free.
NULLs do not conflict in a Postgres unique constraint, so manually entered rows
(external_id IS NULL) are unaffected and no partial index is needed.

tier lives on watchlist rather than instrument because it describes the
relationship between a user and an instrument, not a property of the
instrument. Putting it on instrument would mean a full-table migration the day
a second user exists.

Revision ID: 002_ledger
Revises: 001_domains
"""

from __future__ import annotations

from alembic import op

revision = "002_ledger"
down_revision = "001_domains"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE app_user (
          id            int PRIMARY KEY,
          email         text NOT NULL,
          password_hash text NOT NULL,
          base_currency currency_code NOT NULL DEFAULT 'USD',
          timezone      text NOT NULL DEFAULT 'America/New_York',
          created_at    timestamptz NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE instrument (
          id             serial PRIMARY KEY,
          asset_class    text NOT NULL CHECK (asset_class IN ('equity','etf','crypto')),
          exchange       text NOT NULL,
          display_symbol text NOT NULL,
          currency       currency_code NOT NULL,
          name           text,
          board          text CHECK (board IS NULL OR board IN ('main','chinext','star','st')),
          is_active      boolean NOT NULL DEFAULT true,
          created_at     timestamptz NOT NULL DEFAULT now(),
          UNIQUE (exchange, display_symbol)
        )
    """)

    # The value set of src is coupled to the provider list in Block 01: adding
    # or removing a provider means revisiting this (see the cross-block
    # dependency table in the index doc).
    op.execute("""
        CREATE TABLE instrument_alias (
          src             text NOT NULL,
          provider_symbol text NOT NULL,
          instrument_id   int  NOT NULL REFERENCES instrument(id),
          PRIMARY KEY (src, provider_symbol)
        )
    """)
    op.execute("CREATE INDEX ON instrument_alias (instrument_id)")

    # tier: position=T1, watchlist=T2, benchmark=T3. Only T1 may carry alert
    # rules -- attaching an alert to a 15-minute-delayed quote produces false
    # alarms.
    op.execute("""
        CREATE TABLE watchlist (
          user_id       int  NOT NULL REFERENCES app_user(id),
          instrument_id int  NOT NULL REFERENCES instrument(id),
          tier          text NOT NULL CHECK (tier IN ('position','watchlist','benchmark')),
          added_at      timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (user_id, instrument_id)
        )
    """)

    op.execute("""
        CREATE TABLE txn (
          id              bigserial PRIMARY KEY,
          user_id         int  NOT NULL REFERENCES app_user(id),
          instrument_id   int  NOT NULL REFERENCES instrument(id),
          kind            text NOT NULL CHECK (kind IN
                            ('buy','sell','dividend','split','fee','transfer_in','transfer_out')),
          trade_date      date NOT NULL,
          quantity        qty  NOT NULL,
          price           px,
          fee             amt  NOT NULL DEFAULT 0,
          currency        currency_code NOT NULL,
          split_ratio     ratio,
          source          text NOT NULL DEFAULT 'manual'
                            CHECK (source IN ('manual','csv','snaptrade')),
          external_id     text,
          reverses_txn_id bigint REFERENCES txn(id),
          note            text,
          created_at      timestamptz NOT NULL DEFAULT now(),

          CONSTRAINT sign_in    CHECK (kind NOT IN ('buy','transfer_in')  OR quantity > 0),
          CONSTRAINT sign_out   CHECK (kind NOT IN ('sell','transfer_out') OR quantity < 0),
          CONSTRAINT need_px    CHECK (kind NOT IN ('buy','sell')          OR price IS NOT NULL),
          CONSTRAINT need_ratio CHECK (kind <> 'split'
                                       OR split_ratio IS NOT NULL),
          UNIQUE (user_id, source, external_id)
        )
    """)
    op.execute("CREATE INDEX ON txn (user_id, instrument_id, trade_date)")


def downgrade() -> None:
    for table in ("txn", "watchlist", "instrument_alias", "instrument", "app_user"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
