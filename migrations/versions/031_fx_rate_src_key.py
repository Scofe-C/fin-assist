"""fx_rate: src joins the primary key.

One `(base, quote, rate_date)` may now legitimately have more than one row, because two
providers may both publish EUR/USD for the same Tuesday and neither is wrong.

**Today this buys nothing.** There is one FX provider, Frankfurter, and it publishes one
rate per pair per TARGET working day -- `ingest_poll.fx_through`'s docstring records that
measurement, and it is why the original worry behind this change (an intraday provisional
rate colliding with a final one) turned out not to be real. The change is for the *next*
provider, and it is made now because the alternative is making it under deadline while
somebody is trying to add one.

## What it opens, and what closes it again

Widening the key is the easy half. The half that would have been a silent defect is that
`store/fx`'s three reads answered `DISTINCT ON (base, quote)` ordered only by
`rate_date DESC`, so with two rows for one date Postgres would have returned whichever it
happened to reach -- a wrong exchange rate on the figure ARCHITECTURE calls the single
easiest thing to get wrong in a multi-currency portfolio, chosen by row order, with
nothing in any test able to see it.

So this migration lands together with `domain/valuation.FX_SOURCES`, a declared
preference order that the reads sort by, and `FxConversion.src`, so a reader can see
which source a number actually came from. A migration without those is the defect.

`ON CONFLICT` moves with the key: the upsert used to overwrite a row from another source
for the same pair and date, which is precisely the collapse the wider key exists to stop.

Reversible. `down` narrows the key again, and cannot do so while two sources hold the
same pair and date -- it deletes all but the preferred row first, which is a real loss of
data and is why it says so rather than doing it quietly.
"""

from __future__ import annotations

from alembic import op

revision = "031_fx_rate_src_key"
down_revision = "030_risk_tolerance_number"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fx_rate DROP CONSTRAINT fx_rate_pkey")
    op.execute("ALTER TABLE fx_rate ADD PRIMARY KEY (base, quote, rate_date, src)")
    op.execute(
        "COMMENT ON COLUMN fx_rate.src IS "
        "'The provider that published this rate, and part of the primary key: two "
        "providers may publish the same pair for the same date and neither is wrong. "
        "Which one a reader gets is domain/valuation.FX_SOURCES, never row order.'"
    )


def downgrade() -> None:
    # Narrowing the key needs one row per (base, quote, rate_date), and there may be
    # several. Keeping the preferred source is the only choice that leaves the same
    # numbers behind that the reads were already returning -- but it is still a delete,
    # so it is written out rather than hidden in an `ON CONFLICT`.
    op.execute(
        """
        DELETE FROM fx_rate f
        WHERE EXISTS (
            SELECT 1 FROM fx_rate other
            WHERE other.base = f.base
              AND other.quote = f.quote
              AND other.rate_date = f.rate_date
              AND other.src < f.src
        )
        """
    )
    op.execute("ALTER TABLE fx_rate DROP CONSTRAINT fx_rate_pkey")
    op.execute("ALTER TABLE fx_rate ADD PRIMARY KEY (base, quote, rate_date)")
