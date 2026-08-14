"""015_minute_bar_provenance -- say what minute_bar.src means, and stop the
three price columns being nullable.

Two unrelated defects, both found by running a second provider for the first
time.

**src had no stated meaning.** Block 02's commentary annotates adjust_kind,
minute_bar.high, tick_count and fx_rate's as_of + src, and says nothing about
src on either bar table; the cross-block dependency list names
instrument_alias.src and daily_bar.src and not this one. It reads as a column
copied from daily_bar rather than reasoned about. Meanwhile the two layers
that write it disagreed -- the in-memory accumulator kept the first tick's src
and the upsert here keeps the last -- so the column could not have meant one
thing even if someone had asked. The accumulator now follows the upsert, and
this migration writes the answer down where a reader of the schema will find
it without reading either.

**open, high and low were nullable, on both bar tables.** The px DOMAIN carries
no NOT NULL, and in `open px, high px, low px, close px NOT NULL` the
constraint binds to close alone -- so three of the four price columns accepted
NULL. That is not theoretical for high: GREATEST skips NULL arguments silently,
so a NULL high would merge away without error, and high is the field the alert
sustain check reads. daily_bar is written identically (003_timeseries.py:66)
and has the same hole; it has no writer yet, which makes now the cheapest
moment. Fixed here rather than by editing 003, because 003 is released.

Revision ID: 015_minute_bar_provenance
Revises: 014_seed_instrument_alias
"""

from __future__ import annotations

from alembic import op

revision = "015_minute_bar_provenance"
down_revision = "014_seed_instrument_alias"
branch_labels = None
depends_on = None

# close already has it: the trailing NOT NULL in 003's
# `open px, high px, low px, close px NOT NULL` binds to the last column only.
PRICE_COLUMNS = ("open", "high", "low")
BAR_TABLES = ("minute_bar", "daily_bar")


def upgrade() -> None:
    op.execute("""
        COMMENT ON COLUMN minute_bar.src IS
        'Provider of the most recent tick folded into this bar -- not the '
        'provider of the bar. The row is a column-wise merge (see the upsert '
        'in app/store/bars.py): a streamer restart mid-minute writes it twice, '
        'and if more than one provider is aliased to the instrument the two '
        'writes can come from different feeds. So this value is not provenance '
        'for open, low, volume or tick_count, and a bar that combines feeds '
        'looks exactly like one that does not.'
    """)
    op.execute("""
        COMMENT ON COLUMN minute_bar.tick_count IS
        'Two purposes, per Block 02: a data-quality signal (tick_count = 0 '
        'inside a trading session is an anomaly) and a liquidity hint while '
        'degraded to Alpaca IEX. The second assumes a single feed. IEX carries '
        'roughly 2.5% of volume, so a minute split across two providers '
        'produces a count that is neither feed''s rate -- and that happens '
        'precisely in the degraded state the hint exists for. The anomaly '
        'signal survives mixing; the liquidity hint does not.'
    """)
    op.execute("""
        COMMENT ON COLUMN minute_bar.high IS
        'The field the alert sustain check reads: "held below the threshold '
        'for 60 seconds" means this bar''s high stayed below it. Last price '
        'alone cannot see an intra-minute recovery. NOT NULL since 015 -- '
        'GREATEST ignores NULL arguments, so a null high would have merged '
        'away silently rather than failing.'
    """)

    for table in BAR_TABLES:
        for column in PRICE_COLUMNS:
            op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} SET NOT NULL")


def downgrade() -> None:
    for table in BAR_TABLES:
        for column in PRICE_COLUMNS:
            op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} DROP NOT NULL")

    for column in ("src", "tick_count", "high"):
        op.execute(f"COMMENT ON COLUMN minute_bar.{column} IS NULL")
