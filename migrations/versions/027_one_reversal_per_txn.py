"""027_one_reversal_per_txn -- at most one correction may name any given row.

`reverses_txn_id` has been a self-referencing FK since migration 002 and that FK
is the whole of what the schema checked: the target row exists. It said nothing
about how many rows may point at it, and `domain/ledger.reversal_pairs` is now
built on the assumption that the answer is one.

Two rows naming the same target is not a tidiness problem. Pair removal drops the
target once and both correcting rows, so a position ends up short by whatever the
second correction claimed to undo -- a wrong number with no error anywhere,
produced by a table that is append-only and therefore has no path back.

This is the same shape as `UNIQUE (kind, idempotency_key)` on `job`: a rule the
application already enforces, promoted into a structural constraint so that the
two presses that arrive at the same millisecond lose to the database rather than
to a pre-check that read the table a moment too early. The pre-check in
`services/ledger.reverse_transaction` stays, and it is not redundant: that
function answers refusals with a **token**, and a `UniqueViolation` raised inside
the transaction poisons it instead of returning one. The index is for the race;
the pre-check is for the sentence.

Partial rather than plain. `reverses_txn_id` is NULL on every ordinary row and
NULLs do not conflict in a Postgres unique index -- so a plain index would in
fact work -- but a partial one says out loud that only the corrections are being
constrained, and it does not carry an entry for the tens of thousands of rows
that are not corrections.

Verified before writing this: `fixtures/portfolio/demo_txns.jsonl` holds 42 rows
and none of them is a correction, so nothing in development or in the contract
suite has a duplicate for this to fail on.

Revision ID: 027_one_reversal_per_txn
Revises: 026_retune_trend_rule
"""

from __future__ import annotations

from alembic import op

revision = "027_one_reversal_per_txn"
down_revision = "026_retune_trend_rule"
branch_labels = None
depends_on = None

INDEX = "txn_one_reversal_per_target"


def upgrade() -> None:
    op.execute(
        f"CREATE UNIQUE INDEX {INDEX} ON txn (reverses_txn_id) "
        "WHERE reverses_txn_id IS NOT NULL"
    )


def downgrade() -> None:
    # Dropping an index discards a guarantee and no rows, which is why this
    # downgrade is one line where 024's had to delete audit records first.
    op.execute(f"DROP INDEX IF EXISTS {INDEX}")
