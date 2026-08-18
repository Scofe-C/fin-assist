"""019_seed_demo_instruments -- nine more instruments, so a portfolio has cases in it.

Two instruments could not exercise allocation, sectors, a foreign currency or a
benchmark. These nine can, and they are reference data rather than a fixture for
the same reason 013 and 014 are migrations: `fixtures/ticks/dev.jsonl` names
instruments by id, and the streamer resolves the aliases.

Explicit ids plus `setval`, as 013 does. What is *held* is decided by
`fixtures/portfolio/demo_txns.jsonl`, not here.

Three deliberate absences:

  no watchlist rows   `alert_rule` has no `instrument_id`, so rules fan out over
                      every T1 instrument. Ten of them would make the seeded 5%
                      drawdown rule mail on each. Block 02 gives the promotion to
                      whatever records a transaction.
  no SPY alias        SPY is here for three years of benchmark history, which needs
                      the Alpaca client. A live quote for something nobody holds
                      reads nothing.
  no alpaca alias     018's rule: an alias this build cannot fetch is worse than
                      the row's absence. It lands with the client.

Revision ID: 019_seed_demo_instruments
Revises: 018_bar_provider_alias
"""

from __future__ import annotations

from alembic import op

revision = "019_seed_demo_instruments"
down_revision = "018_bar_provider_alias"
branch_labels = None
depends_on = None

# (id, asset_class, exchange, display_symbol, currency, name)
#
# Five sectors across the equities, so allocation is not one bet: software,
# semiconductors, banking, energy, staples. SPY is ARCX because that is where it
# lists -- and `domain/staleness` gained an ARCX entry with this migration, since
# an exchange missing from those tables takes the *lenient* display default.
#
# BTCEUR is the only foreign-currency row and the only reason `fx_rate` has a
# consumer. It trades on the same keyless Binance endpoints as the USD pairs, so
# it costs no new credential.
INSTRUMENTS = (
    (3, "equity", "XNAS", "MSFT", "USD", "Microsoft Corporation"),
    (4, "equity", "XNAS", "NVDA", "USD", "NVIDIA Corporation"),
    (5, "equity", "XNYS", "JPM", "USD", "JPMorgan Chase & Co."),
    (6, "equity", "XNYS", "XOM", "USD", "Exxon Mobil Corporation"),
    (7, "equity", "XNYS", "KO", "USD", "The Coca-Cola Company"),
    (8, "etf", "ARCX", "SPY", "USD", "SPDR S&P 500 ETF Trust"),
    (9, "crypto", "CRYPTO", "ETHUSDT", "USD", "Ether / Tether"),
    (10, "crypto", "CRYPTO", "SOLUSDT", "USD", "Solana / Tether"),
    (11, "crypto", "CRYPTO", "BTCEUR", "EUR", "Bitcoin / Euro"),
)

# (src, provider_symbol, instrument_id). `finnhub_ws` for the equities -- the free
# tier's 50-symbol quota holds seven; `binance` and `binance_rest` for the coins,
# which speak one symbol space.
ALIASES = (
    ("finnhub_ws", "MSFT", 3),
    ("finnhub_ws", "NVDA", 4),
    ("finnhub_ws", "JPM", 5),
    ("finnhub_ws", "XOM", 6),
    ("finnhub_ws", "KO", 7),
    ("binance", "ETHUSDT", 9),
    ("binance", "SOLUSDT", 10),
    ("binance", "BTCEUR", 11),
    ("binance_rest", "ETHUSDT", 9),
    ("binance_rest", "SOLUSDT", 10),
    ("binance_rest", "BTCEUR", 11),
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
    for src, provider_symbol, instrument_id in ALIASES:
        op.execute(
            f"""
            INSERT INTO instrument_alias (src, provider_symbol, instrument_id)
            VALUES ('{src}', '{provider_symbol}', {instrument_id})
            ON CONFLICT (src, provider_symbol) DO NOTHING
            """  # noqa: S608  fixed literals, no user input reaches this
        )


def downgrade() -> None:
    for src, provider_symbol, _ in ALIASES:
        op.execute(
            f"DELETE FROM instrument_alias WHERE src = '{src}' "
            f"AND provider_symbol = '{provider_symbol}'"  # noqa: S608
        )
    for id_, *_ in INSTRUMENTS:
        op.execute(f"DELETE FROM instrument WHERE id = {id_}")  # noqa: S608
