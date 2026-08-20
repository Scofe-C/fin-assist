"""022_portfolio_metric_reason -- why a portfolio metric has no value.

Design doc: Block 07 section 1.2. Two columns, both nullable, no CHECK.

Migration 011 got the "absent is not zero" half right -- `value` is nullable and
paired with `n_obs`, so NULL says "not computed" rather than 0. What it has no
room for is **which** absence, and `domain/risk_model.METRIC_UNAVAILABLE_KINDS`
names four that have different fixes:

    insufficient_history   fewer than MIN_CORR_OBS dates on which every holding
                           has a return -- wait for the backfill
    weights_withheld       some holding could not be priced, so every weight is
                           withheld all-or-nothing -- go and look at that feed
    not_enough_holdings    fewer than two holdings, so a pairwise statistic has
                           no pair -- nothing to wait for, the question does not
                           apply
    no_benchmark           no benchmark series is configured -- no amount of
                           waiting and no backfill produces one

A single NULL collapses all four, and "wait" versus "fix a feed" versus "this
question does not apply here" are the whole content of the answer. This is the
same distinction Unit 23 established one layer up, where three absences on a
`vol_estimate` row were given three separate names rather than one null.

`domain/risk_model.Metric.__post_init__` already enforces the invariant this
column makes storable: exactly one of `value` and `unavailable_kind` is set. The
table carries no CHECK to that effect on purpose -- the same reason 011 put none
on `metric`. Block 07 is still adding metrics and reasons, and a CHECK would make
each addition a migration; the constraint lives in the application layer, where
the closed set it has to agree with lives too.

`n_holdings` comes along because it is the other half of an actionable refusal.
`insufficient_history` with `n_obs=41` says how much longer to wait, and
`not_enough_holdings` with `n_holdings=1` says what would have to change; a bare
reason says neither. `risk_model.Metric` already carries both.

## The upgrade backfills, because otherwise it writes a row nothing can read

Adding a nullable column leaves any pre-existing NULL-`value` row with a NULL
reason -- and that pair is exactly what `store/portfolio_metric.StoredMetric`
refuses to construct, so such a row becomes unreadable rather than merely
uninformative. Nothing can produce one on a fresh deployment, since the table had
no writer at all before this unit; what produces one is a developer downgrading
past this revision and upgrading again, which was measured rather than imagined.

So the upgrade names the state instead of leaving it: `reason_not_recorded` is a
fifth absence, distinct from the four in `METRIC_UNAVAILABLE_KINDS` because it says
something about *this table's history* rather than about the data -- the row was
written before there was anywhere to put the reason. Re-running
`compute_portfolio_metric` for that day replaces it with the truth, and the token
is what tells a reader that is worth doing.

Revision ID: 022_portfolio_metric_reason
Revises: 021_seed_alpaca_alias
"""

from __future__ import annotations

from alembic import op

revision = "022_portfolio_metric_reason"
down_revision = "021_seed_alpaca_alias"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE portfolio_metric ADD COLUMN unavailable_reason text")
    op.execute("ALTER TABLE portfolio_metric ADD COLUMN n_holdings int")
    # Any row that predates the column. See the module docstring: a NULL value
    # beside a NULL reason is the one pair the reader refuses, so leaving it would
    # turn a historical row into an exception at read time.
    op.execute("""
        UPDATE portfolio_metric
        SET unavailable_reason = 'reason_not_recorded'
        WHERE value IS NULL AND unavailable_reason IS NULL
    """)
    op.execute("""
        COMMENT ON COLUMN portfolio_metric.unavailable_reason IS
          'Why value is NULL, from domain/risk_model.METRIC_UNAVAILABLE_KINDS. '
          'Exactly one of value and unavailable_reason is set; the constraint is '
          'in the application layer because the reason set is still growing.'
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE portfolio_metric DROP COLUMN IF EXISTS n_holdings")
    op.execute("ALTER TABLE portfolio_metric DROP COLUMN IF EXISTS unavailable_reason")
