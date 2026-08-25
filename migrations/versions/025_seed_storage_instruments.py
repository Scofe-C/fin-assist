"""025_seed_storage_instruments -- five more equities, and the alias 021 deferred.

Two unrelated things, in one migration because they are the same statement twice
against the same two tables.

**Five equities.** Two mega-cap technology names the demo portfolio did not hold
(META, AMZN) and three storage makers (MU, WDC, STX). The three are the point: every
equity in this build until now was in a different industry from every other, so
`hhi` and `avg_pairwise_corr` had nothing to say that a reader could recognise. Three
names whose revenue moves with the same memory cycle give the correlation block a
result somebody can check against intuition, which is the only way a statistic like
that is ever validated.

All five are XNAS, so `domain/staleness`'s two threshold tables need no new entry --
unlike 019, which had to add ARCX. An exchange missing from those tables takes the
lenient display default, so a new venue is a change there and a new listing on a known
venue is not.

**And `SPY`'s Alpaca alias.** 021 seeded six equity bar aliases and deliberately not the
ETF: "an alias would start a nightly fetch for a series with no reader. It joins when a
benchmark comparison does." That is still not built -- `services/report` and
`domain/risk_model` both refuse `benchmark`, `risk_context`, `beta_vs_benchmark` and
`benchmark_sigma_percentile` with the unconditional token `no_benchmark`. What changes
here is only the second half of the blocker: those four refusals had **two** causes, no
code and no data, and this removes the one that takes three years to accumulate. Whoever
writes the comparison should not also have to wait for a history to build up first.

**No `watchlist` rows, and that is the one thing this migration must not do.**
`alert_rule` has no `instrument_id`; a rule fans out over every T1 instrument the user
has. So a watchlist row here would put the seeded `btc-drawdown-dev` rule onto META,
which has no reference price, and produce a permanently `INSUFFICIENT_DATA` alert for an
instrument nobody asked it to watch. 019 did exactly that once and it turned five alert
contract tests red. Block 02 also says tier is subscription *intent* while a holding is a
*fact*, and that the two may disagree; what it forbids is automatic **downgrade**, and
not promoting is not a downgrade.

Revision ID: 025_seed_storage_instruments
Revises: 024_alert_enrich_trigger
"""

from __future__ import annotations

from alembic import op

revision = "025_seed_storage_instruments"
down_revision = "024_alert_enrich_trigger"
branch_labels = None
depends_on = None

# (id, asset_class, exchange, display_symbol, currency, name). Explicit ids, followed by
# a `setval`, for 019's reason: the serial has to be moved past them or the next
# `INSERT` without an id collides with a row this file wrote.
INSTRUMENTS = (
    (12, "equity", "XNAS", "META", "USD", "Meta Platforms, Inc."),
    (13, "equity", "XNAS", "AMZN", "USD", "Amazon.com, Inc."),
    (14, "equity", "XNAS", "MU", "USD", "Micron Technology, Inc."),
    (15, "equity", "XNAS", "WDC", "USD", "Western Digital Corporation"),
    (16, "equity", "XNAS", "STX", "USD", "Seagate Technology Holdings plc"),
)

# (src, provider_symbol, instrument_id). Both providers speak the plain US ticker here,
# so provider symbol equals display symbol; Finnhub's `BINANCE:` prefixing is the crypto
# case and crypto does not go through this feed.
#
# `alpaca` is the daily-bar source and `finnhub_ws` the trade feed. They are not two
# writers on one row -- `daily_bar` and `minute_bar` are different tables. The free
# Finnhub tier caps a connection at 50 symbols (`providers/finnhub.MAX_SYMBOLS`); six
# equities were subscribed before this and eleven are after.
ALIASES = (
    ("alpaca", "META", 12),
    ("alpaca", "AMZN", 13),
    ("alpaca", "MU", 14),
    ("alpaca", "WDC", 15),
    ("alpaca", "STX", 16),
    ("finnhub_ws", "META", 12),
    ("finnhub_ws", "AMZN", 13),
    ("finnhub_ws", "MU", 14),
    ("finnhub_ws", "WDC", 15),
    ("finnhub_ws", "STX", 16),
    # Instrument 8, seeded by 013 and aliased by nothing until now. Bars only: SPY is a
    # benchmark, so it needs a history and not a live tick, and adding it to the stream
    # would spend a symbol of the Finnhub quota on a series no page reads.
    ("alpaca", "SPY", 8),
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
    # Aliases first: `instrument_alias.instrument_id` is a foreign key, so the reverse
    # order would fail on the five rows this file also created.
    for src, provider_symbol, _ in ALIASES:
        op.execute(
            f"DELETE FROM instrument_alias WHERE src = '{src}' "
            f"AND provider_symbol = '{provider_symbol}'"  # noqa: S608
        )
    # `daily_bar` **does** carry a foreign key to `instrument` (every partition does), so
    # this fails loudly once a backfill has run rather than orphaning three years of
    # history. That is the same property 019 has and it is the right one: the alternative
    # is a downgrade that silently deletes real market data to make itself possible.
    # Verify up/down/up before backfilling, which is the order the unit's checklist uses.
    for id_, *_ in INSTRUMENTS:
        op.execute(f"DELETE FROM instrument WHERE id = {id_}")  # noqa: S608
