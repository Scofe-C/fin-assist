"""013_seed_skeleton_instruments -- AAPL and BTCUSDT.

CLAUDE.md phase 1 scopes the walking skeleton to one stock and one coin, and
Unit 3 needs both to exist: minute_bar has a foreign key to instrument, and
the streamer drops ticks for ids it cannot resolve.

012_seed deliberately left instruments out, and the reason it gave still
holds -- but it applied to instrument_alias, not to instrument. An alias row
carries a provider_symbol, and the providers' symbol formats are not settled
until Unit 4; guessing at them now would turn into a data-fixing migration
then. The instrument rows themselves carry no provider-specific field, so
they can land now and the aliases follow.

Explicit ids, because fixtures/ticks/dev.jsonl refers to them by number. The
sequence is then advanced past them: `serial` does not notice an explicit
insert, so without setval the next natural insert would collide on id 1 -- a
failure that surfaces later, somewhere unrelated, as a duplicate key error.

The downgrade will refuse to run once these instruments have price history,
because minute_bar references them. That is the right refusal: silently
deleting bars to make a schema rollback succeed would destroy data the
rollback never claimed to touch.

Revision ID: 013_seed_skeleton_instruments
Revises: 012_seed
"""

from __future__ import annotations

from alembic import op

revision = "013_seed_skeleton_instruments"
down_revision = "012_seed"
branch_labels = None
depends_on = None

# exchange is the MIC where one exists. Crypto has no MIC, and Block 03's
# staleness table names the pseudo-exchange CRYPTO, so that is the value --
# the tightest quote-age tolerance in the system keys off it.
INSTRUMENTS = (
    (1, "equity", "XNAS", "AAPL", "USD", "Apple Inc."),
    (2, "crypto", "CRYPTO", "BTCUSDT", "USD", "Bitcoin / Tether"),
)


def upgrade() -> None:
    for id_, asset_class, exchange, symbol, currency, name in INSTRUMENTS:
        op.execute(
            f"""
            INSERT INTO instrument (id, asset_class, exchange, display_symbol,
                                    currency, name)
            VALUES ({id_}, '{asset_class}', '{exchange}', '{symbol}',
                    '{currency}', '{name}')
            ON CONFLICT (exchange, display_symbol) DO NOTHING
            """  # noqa: S608  fixed literals, no user input reaches this
        )
    op.execute(
        "SELECT setval(pg_get_serial_sequence('instrument', 'id'), "
        "(SELECT max(id) FROM instrument))"
    )


def downgrade() -> None:
    for id_, *_ in INSTRUMENTS:
        op.execute(f"DELETE FROM instrument WHERE id = {id_}")  # noqa: S608
