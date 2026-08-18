"""018_bar_provider_alias -- the bar-provider aliases the daily jobs poll by.

`instrument_alias.src` names a *transport*, not a company: 014 seeded
`finnhub_ws` rather than `finnhub` precisely so the REST path against the same
instruments could arrive later without colliding. This is that later.

Only `binance_rest` is seeded. An Alpaca alias would be an alias the running
build cannot fetch -- `ingest_poll` skips one and says so, but reference data
promising a feed nobody implemented is worse than the row's absence. It lands
with the client.

Revision ID: 018_bar_provider_alias
Revises: 017_agent_run_open
"""

from __future__ import annotations

from alembic import op

revision = "018_bar_provider_alias"
down_revision = "017_agent_run_open"
branch_labels = None
depends_on = None

# (src, provider_symbol, instrument_id). Same symbol as the websocket alias:
# klines and the trade stream speak one symbol space.
ALIASES = (("binance_rest", "BTCUSDT", 2),)


def upgrade() -> None:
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
