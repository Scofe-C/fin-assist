"""014_seed_instrument_alias -- the provider symbols 013 deliberately deferred.

012_seed and 013_seed_skeleton_instruments both left instrument_alias empty on
the same grounds: an alias row carries a provider_symbol, and the providers'
symbol formats were not settled. Unit 4 settled them, by connecting.

Two of the four values here were observed rather than assumed:

  binance      Binance names streams in lowercase (btcusdt@trade) and echoes
               the symbol back uppercase in the trade frame. The alias table
               stores what arrives on the wire, so the uppercase form is the
               one that has to match.
  finnhub_ws   Finnhub namespaces non-equity symbols by venue: its crypto
               frames carry BINANCE:BTCUSDT, not BTCUSDT. The same instrument
               reached through a different provider is a different
               provider_symbol, which is exactly why this table is keyed on
               (src, provider_symbol) rather than on the symbol alone. That
               crypto row is deliberately not seeded -- see ALIASES below.

The src values follow the set documented against the column: finnhub_ws rather
than finnhub, because the REST path against these same instruments arrives
later as finnhub_rest and the two must not collide.

AAPL on finnhub_ws is seeded even though no equity frame has been captured yet
-- the documentation puts US trades in the free tier, and the row is what makes
the first session-hours run possible rather than something to add afterwards.

Revision ID: 014_seed_instrument_alias
Revises: 013_seed_skeleton_instruments
"""

from __future__ import annotations

from alembic import op

revision = "014_seed_instrument_alias"
down_revision = "013_seed_skeleton_instruments"
branch_labels = None
depends_on = None

# (src, provider_symbol, instrument_id)
#
# One feed per instrument. Finnhub also serves crypto under a BINANCE: prefix,
# and seeding that row would give instrument 2 two live feeds at once -- but
# Block 01 section 5 rules crypto goes through Binance directly, because the
# free tier's 50-symbol websocket quota is reserved for US equities. Spending
# one of those on a coin Binance streams for free is the trade it rules out.
#
# It is still the only way to exercise the Finnhub path outside US market
# hours, which is worth a lot: the NO_SEQ ordering bug was found that way and
# no equity frame would have shown it any sooner. So it stays available as a
# deliberate local step rather than as shipped data:
#
#   INSERT INTO instrument_alias (src, provider_symbol, instrument_id)
#   VALUES ('finnhub_ws', 'BINANCE:BTCUSDT', 2);
#
# Delete the row when finished. While it exists, instrument 2 has two feeds
# and a minute_bar row can combine them; see the comment on minute_bar.src.
ALIASES = (
    ("finnhub_ws", "AAPL", 1),
    ("binance", "BTCUSDT", 2),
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
