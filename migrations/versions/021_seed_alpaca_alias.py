"""021_seed_alpaca_alias -- the equity bar aliases 018 deferred until the client existed.

018_bar_provider_alias seeded `binance_rest` and said why it stopped there: "An Alpaca
alias would be an alias the running build cannot fetch ... It lands with the client."
This is that. `ingest_poll.BAR_FETCHERS` now has an `alpaca` entry, so these six rows
name a feed the build can actually reach.

Six equities and not the ETF. `SPY` is instrument 8 and nothing holds it: migration 013
created it as a benchmark skeleton, and an alias would start a nightly fetch for a series
with no reader. It joins when a benchmark comparison does.

**These are bar aliases, not stream aliases.** The same six instruments already carry
`finnhub_ws` rows for the trade feed, and that is not two writers on one row: `daily_bar`
and `minute_bar` are different tables and `src` distinguishes the writers within each.
What would break the one-feed-per-instrument rule is pointing the *streamer* at Alpaca as
well, which nothing does -- Alpaca is absent from `stream_sources` on purpose.

Revision ID: 021_seed_alpaca_alias
Revises: 020_account
"""

from __future__ import annotations

from alembic import op

revision = "021_seed_alpaca_alias"
down_revision = "020_account"
branch_labels = None
depends_on = None

# (src, provider_symbol, instrument_id). Alpaca speaks the plain US ticker, so the
# provider symbol equals the display symbol -- unlike Finnhub's `BINANCE:` prefixing.
ALIASES = (
    ("alpaca", "AAPL", 1),
    ("alpaca", "MSFT", 3),
    ("alpaca", "NVDA", 4),
    ("alpaca", "JPM", 5),
    ("alpaca", "XOM", 6),
    ("alpaca", "KO", 7),
)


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
